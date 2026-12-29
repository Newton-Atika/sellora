import hashlib
import hmac
import json
import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone
from .models import SubscriptionPayment

PAYSTACK_BASE_URL = 'https://api.paystack.co'

def _secret_key():
    key = getattr(settings, 'PAYSTACK_SECRET_KEY', '')
    if not key:
        raise ImproperlyConfigured('PAYSTACK_SECRET_KEY is not configured.')
    return key

def initialize_paystack_transaction(payment, email, callback_url):
    key = _secret_key()
    payload = {
        'email': email,
        'amount': payment.amount * 100,
        'currency': payment.currency,
        'reference': payment.reference,
        'callback_url': callback_url,
        'metadata': {
            'business_id': payment.subscription.business_id,
            'subscription_id': payment.subscription_id,
            'payment_id': payment.pk,
            'product': 'Sellora Business Subscription',
        },
    }
    response = requests.post(
        f'{PAYSTACK_BASE_URL}/transaction/initialize',
        json=payload,
        headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'},
        timeout=25,
    )
    response.raise_for_status()
    data = response.json()
    if not data.get('status') or not data.get('data', {}).get('authorization_url'):
        raise ValueError(data.get('message', 'Paystack could not initialize this payment.'))
    payment.authorization_url = data['data']['authorization_url']
    payment.raw_response = data
    payment.save(update_fields=['authorization_url', 'raw_response'])
    return data['data']['authorization_url']

def verify_paystack_transaction(reference):
    response = requests.get(
        f'{PAYSTACK_BASE_URL}/transaction/verify/{reference}',
        headers={'Authorization': f'Bearer {_secret_key()}'},
        timeout=25,
    )
    response.raise_for_status()
    result = response.json()
    if not result.get('status') or result.get('data', {}).get('status') != 'success':
        raise ValueError('Paystack has not confirmed a successful payment.')
    return result['data']

def valid_paystack_signature(raw_body, signature):
    expected = hmac.new(_secret_key().encode(), raw_body, hashlib.sha512).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature)

def apply_verified_payment(payment, data):
    # Idempotent: a callback and webhook may report the same transaction.
    from django.db import transaction
    with transaction.atomic():
        payment = SubscriptionPayment.objects.select_for_update().select_related('subscription').get(pk=payment.pk)
        if payment.status == SubscriptionPayment.Status.SUCCESS:
            return payment
        expected_kobo = payment.amount * 100
        if int(data.get('amount', -1)) != expected_kobo or data.get('currency') != payment.currency:
            raise ValueError('The verified amount or currency does not match this invoice.')
        if data.get('reference') != payment.reference:
            raise ValueError('The verified reference does not match this invoice.')
        paid_at = timezone.now()
        if data.get('paid_at'):
            from django.utils.dateparse import parse_datetime
            parsed = parse_datetime(data['paid_at'])
            if parsed:
                paid_at = parsed
        payment.status = SubscriptionPayment.Status.SUCCESS
        payment.channel = data.get('channel', '')
        payment.paystack_transaction_id = str(data.get('id', ''))
        payment.raw_response = data
        payment.paid_at = paid_at
        payment.save(update_fields=['status', 'channel', 'paystack_transaction_id', 'raw_response', 'paid_at'])
        payment.subscription.activate_from_payment(paid_at)
        return payment
