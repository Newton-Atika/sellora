
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q, F
from django.utils import timezone

from businesses.models import Business
from inventory.models import Product


class Service(models.Model):
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='services'
    )

    name = models.CharField(max_length=200)
    code = models.CharField(max_length=50, blank=True)
    category = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)

    price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )

    estimated_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))]
    )

    is_active = models.BooleanField(default=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_services'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'name'],
                name='unique_service_name_per_business'
            ),
            models.UniqueConstraint(
                fields=['business', 'code'],
                condition=~Q(code=''),
                name='unique_service_code_per_business'
            ),
            models.CheckConstraint(
                condition=Q(price__gt=0),
                name='service_price_positive'
            ),
            models.CheckConstraint(
                condition=Q(estimated_cost__gte=0),
                name='service_estimated_cost_nonnegative'
            ),
        ]

    def __str__(self):
        return self.name


class ServiceMaterial(models.Model):
    """
    Default inventory materials consumed when one unit of a service
    is delivered.

    Example:
    One vehicle service may consume 1 oil filter and 4 litres of oil.
    """

    service = models.ForeignKey(
        Service,
        on_delete=models.CASCADE,
        related_name='materials'
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='used_in_services'
    )

    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))]
    )

    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['product__name']
        constraints = [
            models.UniqueConstraint(
                fields=['service', 'product'],
                name='unique_material_per_service'
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name='service_material_quantity_positive'
            ),
        ]

    def __str__(self):
        return f'{self.product.name} for {self.service.name}'


class ServiceSale(models.Model):

    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]

    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='service_sales'
    )

    reference = models.CharField(max_length=100, blank=True)

    customer_name = models.CharField(max_length=200, blank=True)
    customer_phone = models.CharField(max_length=30, blank=True)

    service_date = models.DateField(default=timezone.localdate)

    subtotal = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    discount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    total_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='DRAFT'
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_service_sales'
    )

    completed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-service_date', '-created_at']
        indexes = [
            models.Index(fields=['business', 'service_date']),
            models.Index(fields=['business', 'status']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(subtotal__gte=0),
                name='service_sale_subtotal_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(discount__gte=0),
                name='service_sale_discount_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(total_amount__gte=0),
                name='service_sale_total_nonnegative'
            ),
        ]

    def __str__(self):
        return self.reference or f'Service transaction #{self.pk}'

    @property
    def amount_paid(self):
        return self.payments.aggregate(
            total=models.Sum('amount')
        )['total'] or Decimal('0.00')

    @property
    def balance_due(self):
        return max(
            self.total_amount - self.amount_paid,
            Decimal('0.00')
        )

    @property
    def payment_status(self):
        if self.amount_paid <= 0:
            return 'UNPAID'

        if self.amount_paid < self.total_amount:
            return 'PARTIALLY_PAID'

        return 'PAID'


class ServiceSaleItem(models.Model):

    service_sale = models.ForeignKey(
        ServiceSale,
        on_delete=models.CASCADE,
        related_name='items'
    )

    service = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        related_name='sale_items'
    )

    # Snapshots preserve historical transaction details.
    service_name = models.CharField(max_length=200)
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))]
    )

    unit_price = models.DecimalField(
        max_digits=14,
        decimal_places=2
    )

    unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    discount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    line_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    class Meta:
        ordering = ['id']
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name='service_sale_item_quantity_positive'
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0),
                name='service_sale_item_price_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0),
                name='service_sale_item_cost_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(discount__gte=0),
                name='service_sale_item_discount_nonnegative'
            ),
        ]

    def __str__(self):
        return self.service_name


class ServiceSaleMaterial(models.Model):
    """
    Records the actual material quantities consumed by a completed
    service transaction.
    """

    service_sale_item = models.ForeignKey(
        ServiceSaleItem,
        on_delete=models.PROTECT,
        related_name='materials_used'
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='service_sale_consumptions'
    )

    product_name = models.CharField(max_length=200)

    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3
    )

    unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    total_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name='service_consumed_quantity_positive'
            ),
        ]


class ServiceSalePayment(models.Model):

    PAYMENT_METHODS = [
        ('CASH', 'Cash'),
        ('MPESA', 'M-Pesa'),
        ('BANK', 'Bank Transfer'),
        ('CARD', 'Card'),
        ('CHEQUE', 'Cheque'),
        ('OTHER', 'Other'),
    ]

    service_sale = models.ForeignKey(
        ServiceSale,
        on_delete=models.PROTECT,
        related_name='payments'
    )

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )

    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHODS,
        default='CASH'
    )

    payment_date = models.DateField(default=timezone.localdate)

    reference = models.CharField(max_length=100, blank=True)
    notes = models.CharField(max_length=255, blank=True)

    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='recorded_service_payments'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-payment_date', '-created_at']
        indexes = [
            models.Index(fields=['service_sale', 'payment_date']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name='service_payment_amount_positive'
            ),
        ]

    def __str__(self):
        return f'{self.service_sale} - {self.amount}'
