
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from businesses.models import Business
from inventory.models import Product


class Supplier(models.Model):

    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='suppliers'
    )

    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    location = models.CharField(max_length=200, blank=True)
    address = models.TextField(blank=True)
    payment_terms = models.CharField(max_length=150, blank=True)
    notes = models.TextField(blank=True)

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'name'],
                name='unique_supplier_name_per_business'
            )
        ]

    def __str__(self):
        return self.name

    @property
    def total_purchases(self):
        return self.purchases.exclude(
            status='CANCELLED'
        ).aggregate(
            total=Sum('items__quantity')
        )['total'] or Decimal('0')

    @property
    def total_purchase_value(self):
        return sum(
            (
                purchase.total_amount
                for purchase in self.purchases.exclude(
                    status='CANCELLED'
                )
            ),
            Decimal('0')
        )

    @property
    def total_paid(self):
        return self.payments.aggregate(
            total=Sum('amount')
        )['total'] or Decimal('0')

    @property
    def outstanding_balance(self):
        return sum(
            (
                purchase.balance_due
                for purchase in self.purchases.exclude(
                    status='CANCELLED'
                )
            ),
            Decimal('0')
        )


class Purchase(models.Model):

    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('ORDERED', 'Ordered'),
        ('PARTIALLY_RECEIVED', 'Partially Received'),
        ('RECEIVED', 'Fully Received'),
        ('CANCELLED', 'Cancelled'),
    ]

    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='purchases'
    )

    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name='purchases'
    )

    reference = models.CharField(
        max_length=30,
        editable=False
    )

    supplier_invoice_number = models.CharField(
        max_length=100,
        blank=True
    )

    purchase_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField(null=True, blank=True)

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default='DRAFT'
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_purchases'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'reference'],
                name='unique_purchase_reference_per_business'
            )
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = f"PUR-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return self.reference

    @property
    def total_amount(self):
        return sum(
            (item.line_total for item in self.items.all()),
            Decimal('0')
        )

    @property
    def total_received_value(self):
        return sum(
            (item.received_value for item in self.items.all()),
            Decimal('0')
        )

    @property
    def amount_paid(self):
        return self.payments.aggregate(
            total=Sum('amount')
        )['total'] or Decimal('0')

    @property
    def balance_due(self):
        return max(
            self.total_amount - self.amount_paid,
            Decimal('0')
        )

    @property
    def payment_status(self):
        if self.amount_paid <= 0:
            return 'UNPAID'

        if self.amount_paid >= self.total_amount:
            return 'PAID'

        return 'PARTIALLY_PAID'

    @property
    def total_items(self):
        return self.items.count()


class PurchaseItem(models.Model):

    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.CASCADE,
        related_name='items'
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='purchase_items'
    )

    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3
    )

    received_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=Decimal('0.000')
    )

    unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name='purchase_item_quantity_positive'
            ),
            models.CheckConstraint(
                condition=models.Q(received_quantity__gte=0),
                name='purchase_item_received_nonnegative'
            ),
            models.CheckConstraint(
                condition=models.Q(unit_cost__gte=0),
                name='purchase_item_cost_nonnegative'
            ),
        ]

    def __str__(self):
        return f'{self.product.name} - {self.purchase.reference}'

    @property
    def line_total(self):
        return self.quantity * self.unit_cost

    @property
    def received_value(self):
        return self.received_quantity * self.unit_cost

    @property
    def remaining_quantity(self):
        return max(
            self.quantity - self.received_quantity,
            Decimal('0')
        )

    @property
    def is_fully_received(self):
        return self.received_quantity >= self.quantity


class SupplierPayment(models.Model):

    PAYMENT_METHODS = [
        ('CASH', 'Cash'),
        ('MPESA', 'M-Pesa'),
        ('BANK', 'Bank Transfer'),
        ('CHEQUE', 'Cheque'),
        ('OTHER', 'Other'),
    ]

    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='supplier_payments'
    )

    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name='payments'
    )

    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.PROTECT,
        related_name='payments'
    )

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2
    )

    payment_date = models.DateField(default=timezone.localdate)

    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHODS,
        default='CASH'
    )

    reference = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-payment_date', '-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name='supplier_payment_amount_positive'
            )
        ]

    def __str__(self):
        return f'{self.supplier.name} - {self.amount}'
