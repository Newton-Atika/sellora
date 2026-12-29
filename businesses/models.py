from django.conf import settings
from django.db import models


class Business(models.Model):

    CATEGORY_CHOICES = [
        ('retail', 'Retail & General Trading'),
        ('wholesale', 'Wholesale & Distribution'),
        ('manufacturing', 'Manufacturing & Production'),
        ('food', 'Food, Bakery & Hospitality'),
        ('agriculture', 'Agriculture & Agribusiness'),
        ('salon', 'Beauty, Salon & Personal Care'),
        ('professional', 'Professional Services'),
        ('transport', 'Transport & Logistics'),
        ('construction', 'Construction & Hardware'),
        ('technology', 'Technology & Electronics'),
        ('health', 'Health & Wellness'),
        ('education', 'Education & Training'),
        ('other', 'Other'),
    ]

    CURRENCY_CHOICES = [
        ('KES', 'Kenyan Shilling (KES)'),
        ('USD', 'US Dollar (USD)'),
        ('UGX', 'Ugandan Shilling (UGX)'),
        ('TZS', 'Tanzanian Shilling (TZS)'),
        ('RWF', 'Rwandan Franc (RWF)'),
        ('EUR', 'Euro (EUR)'),
        ('GBP', 'British Pound (GBP)'),
    ]

    name = models.CharField(max_length=200)

    category = models.CharField(
        max_length=30,
        choices=CATEGORY_CHOICES,
        default='other'
    )

    custom_category = models.CharField(
        max_length=100,
        blank=True
    )

    location = models.CharField(
        max_length=200,
        blank=True
    )

    currency = models.CharField(
        max_length=3,
        choices=CURRENCY_CHOICES,
        default='KES'
    )

    # The user who originally created the business.
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_businesses'
    )

    # Business capabilities. All are available by default.
    # They can be disabled later in business settings.
    supports_trading = models.BooleanField(default=True)
    supports_manufacturing = models.BooleanField(default=True)
    supports_services = models.BooleanField(default=True)

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class BusinessMembership(models.Model):

    ROLE_CHOICES = [
        ('owner', 'Owner'),
        ('admin', 'Administrator'),
        ('manager', 'Manager'),
        ('cashier', 'Cashier'),
        ('inventory', 'Inventory Clerk'),
        ('accountant', 'Accountant'),
        ('staff', 'Staff'),
        ('custom', 'Custom permissions'),
    ]

    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='memberships'
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='business_memberships'
    )

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default='staff'
    )

    is_active = models.BooleanField(default=True)

    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['joined_at']
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'user'],
                name='unique_business_membership'
            )
        ]

    def __str__(self):
        return f'{self.user} - {self.business} ({self.role})'

class BusinessModulePermission(models.Model):
    """Granular permissions for one member in one business module."""

    MODULE_CHOICES = [
        ('dashboard', 'Dashboard'),
        ('sales', 'Sales & Customers'),
        ('inventory', 'Inventory'),
        ('purchases', 'Purchases & Suppliers'),
        ('expenses', 'Expenses'),
        ('manufacturing', 'Manufacturing'),
        ('services', 'Services'),
        ('reports', 'Reports & Analytics'),
        ('team', 'Team & Access'),
        ('settings', 'Business Settings'),
    ]

    membership = models.ForeignKey(
        BusinessMembership,
        on_delete=models.CASCADE,
        related_name='module_permissions'
    )
    module = models.CharField(max_length=30, choices=MODULE_CHOICES)
    can_view = models.BooleanField(default=False)
    can_create = models.BooleanField(default=False)
    can_edit = models.BooleanField(default=False)
    can_delete = models.BooleanField(default=False)
    can_process = models.BooleanField(default=False)
    can_view_financials = models.BooleanField(default=False)

    class Meta:
        ordering = ['module']
        constraints = [
            models.UniqueConstraint(
                fields=['membership', 'module'],
                name='unique_membership_module_permission'
            )
        ]

    def __str__(self):
        return f'{self.membership} - {self.get_module_display()}'


class TeamActivityLog(models.Model):
    ACTION_CHOICES = [
        ('created', 'Created account / membership'),
        ('permissions', 'Changed permissions'),
        ('suspended', 'Suspended access'),
        ('activated', 'Activated access'),
        ('password_reset', 'Reset password'),
        ('removed', 'Removed from business'),
    ]

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name='team_activity')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='team_actions_performed')
    target_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='team_actions_received')
    action = models.CharField(max_length=30, choices=ACTION_CHOICES)
    description = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.business}: {self.get_action_display()} - {self.target_user}'
