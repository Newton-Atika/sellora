import uuid
from datetime import timedelta
from django.conf import settings
from django.db import models
from django.utils import timezone

class SubscriptionPlan(models.Model):
    name = models.CharField(max_length=80, default='Sellora Business')
    amount = models.PositiveIntegerField(default=200, help_text='Price in KES')
    currency = models.CharField(max_length=3, default='KES')
    duration_days = models.PositiveSmallIntegerField(default=30)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f'{self.name} - {self.currency} {self.amount}/month'

class BusinessSubscription(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Payment required'
        ACTIVE = 'active', 'Active'
        PAST_DUE = 'past_due', 'Payment grace period'
        SUSPENDED = 'suspended', 'Suspended'
        CANCELLED = 'cancelled', 'Cancelled'

    business = models.OneToOneField('businesses.Business', on_delete=models.CASCADE, related_name='subscription')
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT, related_name='subscriptions')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    started_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    grace_period_hours = models.PositiveSmallIntegerField(default=24)
    last_payment_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def grace_expires_at(self):
        if not self.expires_at:
            return None
        return self.expires_at + timedelta(hours=self.grace_period_hours)

    def has_access(self, at=None):
        at = at or timezone.now()
        if self.status not in (self.Status.ACTIVE, self.Status.PAST_DUE):
            return False
        return bool(self.expires_at and at < self.grace_expires_at)

    def refresh_status(self, at=None, save=True):
        at = at or timezone.now()
        if self.status in (self.Status.CANCELLED, self.Status.PENDING):
            return self.status
        if not self.expires_at:
            new_status = self.Status.PENDING
        elif at < self.expires_at:
            new_status = self.Status.ACTIVE
        elif at < self.grace_expires_at:
            new_status = self.Status.PAST_DUE
        else:
            new_status = self.Status.SUSPENDED
        if new_status != self.status:
            self.status = new_status
            if save:
                self.save(update_fields=['status', 'updated_at'])
        return self.status

    def activate_from_payment(self, paid_at=None):
        paid_at = paid_at or timezone.now()
        # Renew from the current expiry if the business pays before expiry;
        # otherwise start the next 30-day period from payment confirmation.
        base = self.expires_at if self.expires_at and self.expires_at > paid_at else paid_at
        self.started_at = self.started_at or paid_at
        self.expires_at = base + timedelta(days=self.plan.duration_days)
        self.last_payment_at = paid_at
        self.status = self.Status.ACTIVE
        self.save(update_fields=['started_at', 'expires_at', 'last_payment_at', 'status', 'updated_at'])

    def __str__(self):
        return f'{self.business} - {self.get_status_display()}'

class SubscriptionPayment(models.Model):
    class Status(models.TextChoices):
        INITIALIZED = 'initialized', 'Awaiting payment'
        SUCCESS = 'success', 'Successful'
        FAILED = 'failed', 'Failed'

    subscription = models.ForeignKey(BusinessSubscription, on_delete=models.CASCADE, related_name='payments')
    reference = models.CharField(max_length=100, unique=True)
    amount = models.PositiveIntegerField(help_text='Amount in KES')
    currency = models.CharField(max_length=3, default='KES')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.INITIALIZED)
    channel = models.CharField(max_length=40, blank=True)
    paystack_transaction_id = models.CharField(max_length=80, blank=True)
    authorization_url = models.URLField(blank=True)
    raw_response = models.JSONField(default=dict, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.reference} - {self.status}'

class SubscriptionEvent(models.Model):
    subscription = models.ForeignKey(BusinessSubscription, on_delete=models.CASCADE, related_name='events')
    event_type = models.CharField(max_length=80)
    event_key = models.CharField(max_length=160, unique=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.event_type} - {self.subscription.business}'
