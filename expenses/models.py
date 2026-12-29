
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum, Q
from django.utils import timezone


class ExpenseCategory(models.Model):

    CATEGORY_TYPES = [
        ('OPERATING', 'Operating Expense'),
        ('DIRECT', 'Direct Business Cost'),
    ]

    business = models.ForeignKey(
        'businesses.Business',
        on_delete=models.CASCADE,
        related_name='expense_categories'
    )

    name = models.CharField(max_length=120)

    category_type = models.CharField(
        max_length=20,
        choices=CATEGORY_TYPES,
        default='OPERATING'
    )

    description = models.CharField(
        max_length=255,
        blank=True
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'name'],
                name='unique_expense_category_per_business'
            )
        ]

    def __str__(self):
        return self.name


class Expense(models.Model):

    STATUS_CHOICES = [
        ('RECORDED', 'Recorded'),
        ('VOID', 'Voided'),
    ]

    business = models.ForeignKey(
        'businesses.Business',
        on_delete=models.CASCADE,
        related_name='expenses'
    )

    category = models.ForeignKey(
        ExpenseCategory,
        on_delete=models.PROTECT,
        related_name='expenses'
    )

    title = models.CharField(max_length=200)

    description = models.TextField(blank=True)

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )

    expense_date = models.DateField(default=timezone.localdate)

    due_date = models.DateField(
        null=True,
        blank=True
    )

    reference = models.CharField(
        max_length=100,
        blank=True
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='RECORDED'
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_expenses'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-expense_date', '-created_at']
        indexes = [
            models.Index(
                fields=['business', 'expense_date'],
                name='expense_business_date_idx'
            ),
            models.Index(
                fields=['business', 'status'],
                name='expense_business_status_idx'
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name='expense_amount_positive'
            )
        ]

    def __str__(self):
        return self.title

    @property
    def amount_paid(self):
        result = self.payments.aggregate(
            total=Sum('amount')
        )['total']

        return result or Decimal('0.00')

    @property
    def balance_due(self):
        return max(
            self.amount - self.amount_paid,
            Decimal('0.00')
        )

    @property
    def payment_status(self):
        if self.status == 'VOID':
            return 'void'

        paid = self.amount_paid

        if paid <= 0:
            return 'unpaid'

        if paid >= self.amount:
            return 'paid'

        return 'partially_paid'


class ExpensePayment(models.Model):

    PAYMENT_METHODS = [
        ('CASH', 'Cash'),
        ('MPESA', 'M-Pesa'),
        ('BANK', 'Bank Transfer'),
        ('CARD', 'Card'),
        ('CHEQUE', 'Cheque'),
        ('OTHER', 'Other'),
    ]

    expense = models.ForeignKey(
        Expense,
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

    reference = models.CharField(
        max_length=100,
        blank=True
    )

    notes = models.TextField(blank=True)

    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='recorded_expense_payments'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-payment_date', '-created_at']
        indexes = [
            models.Index(
                fields=['expense', 'payment_date'],
                name='expense_payment_date_idx'
            )
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name='expense_payment_amount_positive'
            )
        ]

    def __str__(self):
        return f'{self.expense.title} - {self.amount}'
