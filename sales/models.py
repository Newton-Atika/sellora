
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone


def generate_sale_number():
    return f"SL-{timezone.localdate():%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


class Customer(models.Model):

    business = models.ForeignKey(
        'businesses.Business',
        on_delete=models.CASCADE,
        related_name='customers'
    )

    name = models.CharField(max_length=200)

    phone = models.CharField(max_length=30, blank=True)

    email = models.EmailField(blank=True)

    location = models.CharField(max_length=150, blank=True)

    address = models.TextField(blank=True)

    notes = models.TextField(blank=True)

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'name', 'phone'],
                condition=~Q(phone=''),
                name='unique_customer_business_name_phone'
            )
        ]

    def __str__(self):
        return self.name

    @property
    def total_purchases(self):
        return self.sales.filter(
            status='COMPLETED'
        ).count()

    @property
    def total_spent(self):
        return self.sales.filter(
            status='COMPLETED'
        ).aggregate(
            total=Sum('total_amount')
        )['total'] or Decimal('0.00')


class Sale(models.Model):

    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]

    business = models.ForeignKey(
        'businesses.Business',
        on_delete=models.CASCADE,
        related_name='sales'
    )

    sale_number = models.CharField(
        max_length=40,
        unique=True,
        default=generate_sale_number,
        editable=False
    )

    customer = models.ForeignKey(
        Customer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sales'
    )

    sale_date = models.DateField(default=timezone.localdate)

    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default='DRAFT'
    )

    subtotal = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    discount_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    tax_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    total_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_sales'
    )

    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='completed_sales'
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['business', 'status']),
            models.Index(fields=['business', 'sale_date']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(subtotal__gte=0),
                name='sale_subtotal_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(discount_total__gte=0),
                name='sale_discount_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(tax_total__gte=0),
                name='sale_tax_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(total_amount__gte=0),
                name='sale_total_nonnegative'
            ),
        ]

    def __str__(self):
        return self.sale_number

    @property
    def amount_paid(self):
        return self.payments.aggregate(
            total=Sum('amount')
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

    @property
    def gross_profit(self):
        if self.status != 'COMPLETED':
            return Decimal('0.00')

        return sum(
            (
                item.line_total - item.line_cost
                for item in self.items.all()
            ),
            Decimal('0.00')
        )


class SaleItem(models.Model):

    sale = models.ForeignKey(
        Sale,
        on_delete=models.CASCADE,
        related_name='items'
    )

    product = models.ForeignKey(
        'inventory.Product', on_delete=models.PROTECT, related_name='sale_items'
    )

    batch = models.ForeignKey(
        'inventory.StockBatch', on_delete=models.PROTECT,
        related_name='sale_items', null=True, blank=True
    )

    # Historical snapshots. These should not change when
    # the product catalogue is updated.
    product_name = models.CharField(max_length=200)

    product_sku = models.CharField(
        max_length=80,
        blank=True
    )

    unit = models.CharField(
        max_length=30,
        default='pcs'
    )

    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3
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

    discount_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00')
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name='sale_item_quantity_positive'
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0),
                name='sale_item_price_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0),
                name='sale_item_cost_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(discount_amount__gte=0),
                name='sale_item_discount_nonnegative'
            ),
        ]

    def __str__(self):
        return f'{self.product_name} - {self.quantity}'

    @property
    def gross_line_total(self):
        return self.quantity * self.unit_price

    @property
    def line_total(self):
        return self.gross_line_total - self.discount_amount

    @property
    def line_cost(self):
        return self.quantity * self.unit_cost

    @property
    def line_profit(self):
        return self.line_total - self.line_cost


class SalePayment(models.Model):

    PAYMENT_METHODS = [
        ('CASH', 'Cash'),
        ('MPESA', 'M-Pesa'),
        ('BANK', 'Bank Transfer'),
        ('CARD', 'Card'),
        ('CHEQUE', 'Cheque'),
        ('OTHER', 'Other'),
    ]

    sale = models.ForeignKey(
        Sale,
        on_delete=models.PROTECT,
        related_name='payments'
    )

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2
    )

    payment_method = models.CharField(
        max_length=15,
        choices=PAYMENT_METHODS,
        default='CASH'
    )

    payment_date = models.DateField(default=timezone.localdate)

    reference = models.CharField(
        max_length=100,
        blank=True
    )

    notes = models.TextField(blank=True)

    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='received_sale_payments'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-payment_date', '-created_at']
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name='sale_payment_amount_positive'
            )
        ]

    def __str__(self):
        return f'{self.sale.sale_number} - {self.amount}'
