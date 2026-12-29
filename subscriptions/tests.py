from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from businesses.models import Business
from django.contrib.auth import get_user_model
from .models import SubscriptionPlan, BusinessSubscription

class SubscriptionAccessTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username='owner@example.com', email='owner@example.com', password='test-pass-123')
        self.business = Business.objects.create(name='Test Shop', created_by=user)
        self.plan = SubscriptionPlan.objects.create(name='Test Plan', amount=200, duration_days=30)
        self.sub = BusinessSubscription.objects.create(business=self.business, plan=self.plan)

    def test_pending_subscription_has_no_access(self):
        self.assertFalse(self.sub.has_access())

    def test_paid_subscription_has_access(self):
        now = timezone.now()
        self.sub.status = BusinessSubscription.Status.ACTIVE
        self.sub.expires_at = now + timedelta(days=10)
        self.assertTrue(self.sub.has_access(now))

    def test_one_day_grace_period(self):
        now = timezone.now()
        self.sub.status = BusinessSubscription.Status.PAST_DUE
        self.sub.expires_at = now - timedelta(hours=12)
        self.assertTrue(self.sub.has_access(now))
        self.assertFalse(self.sub.has_access(now + timedelta(hours=13)))
