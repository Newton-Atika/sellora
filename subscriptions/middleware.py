import re
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from .views import ensure_subscription

class BusinessSubscriptionMiddleware:
    """Require a paid subscription before any business module URL can be used."""
    BUSINESS_PATHS = (
        re.compile(r'^/business/(?P<business_id>\d+)/'),
        re.compile(r'^/inventory/(?P<business_id>\d+)/'),
        re.compile(r'^/purchases/(?P<business_id>\d+)/'),
    )

    EXEMPT_NAMES = {'subscriptions:billing', 'subscriptions:start_payment', 'subscriptions:callback'}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            match = None
            for pattern in self.BUSINESS_PATHS:
                match = pattern.match(request.path)
                if match:
                    break
            if match:
                business_id = int(match.group('business_id'))
                from businesses.models import BusinessMembership
                membership = BusinessMembership.objects.select_related('business').filter(
                    business_id=business_id, user=request.user, is_active=True, business__is_active=True
                ).first()
                if membership:
                    subscription = ensure_subscription(membership.business)
                    subscription.refresh_status()
                    if not subscription.has_access():
                        return redirect(reverse('subscriptions:billing', kwargs={'business_id': business_id}))
        return self.get_response(request)
