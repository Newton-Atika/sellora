import json
import uuid
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from businesses.models import BusinessMembership
from .models import BusinessSubscription, SubscriptionPayment, SubscriptionPlan, SubscriptionEvent
from .services import initialize_paystack_transaction, verify_paystack_transaction, valid_paystack_signature, apply_verified_payment


def ensure_default_plan():
    plan, _ = SubscriptionPlan.objects.get_or_create(
        name='Sellora Business',
        defaults={'amount': 200, 'currency': 'KES', 'duration_days': 30, 'is_active': True},
    )
    return plan

def ensure_subscription(business):
    plan = ensure_default_plan()
    subscription, _ = BusinessSubscription.objects.get_or_create(
        business=business, defaults={'plan': plan, 'status': BusinessSubscription.Status.PENDING},
    )
    return subscription

def _membership(request, business_id):
    return get_object_or_404(
        BusinessMembership.objects.select_related('business'),
        business_id=business_id, user=request.user, is_active=True, business__is_active=True,
    )

def _is_owner(membership):
    return membership.role == 'owner' or membership.business.created_by_id == membership.user_id

@login_required
def billing(request, business_id):
    membership = _membership(request, business_id)
    subscription = ensure_subscription(membership.business)
    subscription.refresh_status()
    payments = subscription.payments.order_by('-created_at')[:10]
    return render(request, 'subscriptions/billing.html', {
        'business': membership.business, 'membership': membership,
        'subscription': subscription, 'payments': payments,
        'is_owner': _is_owner(membership),
    })

@login_required
def start_payment(request, business_id):
    if request.method != 'POST':
        return HttpResponseBadRequest('POST required.')
    membership = _membership(request, business_id)
    if not _is_owner(membership):
        raise PermissionDenied('Only the business owner can pay for this subscription.')
    subscription = ensure_subscription(membership.business)
    subscription.refresh_status()
    if subscription.has_access() and subscription.expires_at and subscription.expires_at > timezone.now():
        messages.info(request, 'Your Sellora subscription is already active.')
        return redirect('subscriptions:billing', business_id=business_id)
    if not getattr(settings, 'PAYSTACK_SECRET_KEY', ''):
        messages.error(request, 'Payments are not configured yet. Please contact Sellora support.')
        return redirect('subscriptions:billing', business_id=business_id)
    with transaction.atomic():
        payment = SubscriptionPayment.objects.create(
            subscription=subscription,
            reference=f'SELLORA-{business_id}-{uuid.uuid4().hex[:18].upper()}',
            amount=subscription.plan.amount,
            currency=subscription.plan.currency,
        )
    callback = request.build_absolute_uri(reverse('subscriptions:callback'))
    try:
        url = initialize_paystack_transaction(payment, request.user.email, callback)
    except Exception as exc:
        payment.status = SubscriptionPayment.Status.FAILED
        payment.raw_response = {'initialization_error': str(exc)[:500]}
        payment.save(update_fields=['status', 'raw_response'])
        messages.error(request, 'We could not start your payment. Please try again.')
        return redirect('subscriptions:billing', business_id=business_id)
    return redirect(url)

@login_required
def payment_callback(request):
    reference = request.GET.get('reference') or request.GET.get('trxref')
    if not reference:
        messages.error(request, 'Payment reference was not provided.')
        return redirect('businesses:list')
    payment = get_object_or_404(SubscriptionPayment.objects.select_related('subscription__business'), reference=reference)
    business_id = payment.subscription.business_id
    membership = _membership(request, business_id)
    try:
        data = verify_paystack_transaction(reference)
        apply_verified_payment(payment, data)
        SubscriptionEvent.objects.get_or_create(
            event_key=f'payment-success:{reference}',
            defaults={'subscription': payment.subscription, 'event_type': 'payment_success', 'details': {'channel': data.get('channel', '')}},
        )
        messages.success(request, 'Payment confirmed. Your Sellora subscription is active!')
    except Exception:
        messages.error(request, 'We could not confirm this payment yet. Your workspace remains protected until Paystack confirms it.')
    return redirect('subscriptions:billing', business_id=business_id)

@csrf_exempt
def paystack_webhook(request):
    if request.method != 'POST':
        return HttpResponseBadRequest('POST required.')
    try:
        if not valid_paystack_signature(request.body, request.headers.get('x-paystack-signature', '')):
            return HttpResponse(status=401)
        event = json.loads(request.body.decode('utf-8'))
        if event.get('event') == 'charge.success':
            data = event.get('data') or {}
            reference = data.get('reference')
            if reference:
                payment = SubscriptionPayment.objects.select_related('subscription').filter(reference=reference).first()
                if payment:
                    verified = verify_paystack_transaction(reference)
                    apply_verified_payment(payment, verified)
                    SubscriptionEvent.objects.get_or_create(
                        event_key=f'paystack-webhook:{reference}',
                        defaults={'subscription': payment.subscription, 'event_type': 'paystack_charge_success', 'details': {'transaction_id': str(data.get('id', ''))}},
                    )
        return HttpResponse(status=200)
    except Exception:
        # A non-200 response lets Paystack retry delivery; duplicate processing is safe.
        return HttpResponse(status=400)
