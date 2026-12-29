from datetime import timedelta
from django.core.management.base import BaseCommand
from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone
from subscriptions.models import BusinessSubscription, SubscriptionEvent

class Command(BaseCommand):
    help = 'Send subscription expiry reminders and suspend subscriptions after the 24-hour grace period.'

    def handle(self, *args, **options):
        now = timezone.now()
        qs = BusinessSubscription.objects.select_related('business', 'business__created_by', 'plan').exclude(status__in=['pending', 'cancelled'])
        reminders = suspended = 0
        for sub in qs.iterator():
            sub.refresh_status(now)
            if not sub.expires_at:
                continue
            owner = sub.business.created_by
            grace_end = sub.grace_expires_at

            # Send the expiry reminder once during the 24-hour grace window.
            if sub.expires_at <= now < grace_end:
                key = f'expiry-reminder:{sub.pk}:{sub.expires_at.isoformat()}'
                event, created = SubscriptionEvent.objects.get_or_create(
                    event_key=key,
                    defaults={'subscription': sub, 'event_type': 'expiry_reminder', 'details': {'recipient': owner.email}},
                )
                if created and owner.email:
                    send_mail(
                        subject='Your Sellora subscription needs renewal',
                        message=(f'Hello {owner.first_name or "there"},\n\nYour Sellora subscription for {sub.business.name} has expired. '
                                 f'You have 24 hours to renew for KSh {sub.plan.amount}. After that, workspace access will be suspended. '
                                 'Your business data will remain safe.\n\nOpen Sellora and visit Billing to renew.'),
                        from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
                        recipient_list=[owner.email], fail_silently=True,
                    )
                    reminders += 1

            # This check is time-based, not transition-based: middleware may
            # already have changed the status before this scheduled command runs.
            if now >= grace_end:
                key = f'suspended-notice:{sub.pk}:{sub.expires_at.isoformat()}'
                event, created = SubscriptionEvent.objects.get_or_create(
                    event_key=key,
                    defaults={'subscription': sub, 'event_type': 'subscription_suspended', 'details': {'recipient': owner.email}},
                )
                if created and owner.email:
                    send_mail(
                        subject='Sellora workspace access is paused',
                        message=(f'Hello {owner.first_name or "there"},\n\nThe 24-hour renewal grace period for {sub.business.name} has ended. '
                                 'Your workspace is now paused until payment is confirmed. Your data is retained. Sign in and open Billing to reactivate.'),
                        from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
                        recipient_list=[owner.email], fail_silently=True,
                    )
                    suspended += 1
        self.stdout.write(self.style.SUCCESS(f'Processed subscriptions. Reminders sent: {reminders}; suspensions: {suspended}.'))
