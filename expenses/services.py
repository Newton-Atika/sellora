
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Expense, ExpenseCategory, ExpensePayment


@transaction.atomic
def create_expense(
    *,
    business,
    category,
    title,
    amount,
    expense_date,
    user,
    description='',
    due_date=None,
    reference='',
    notes=''
):
    amount = Decimal(str(amount))

    if amount <= 0:
        raise ValidationError('Expense amount must be greater than zero.')

    category = ExpenseCategory.objects.get(
        pk=category.pk,
        business=business,
        is_active=True
    )

    expense = Expense.objects.create(
        business=business,
        category=category,
        title=title.strip(),
        description=description,
        amount=amount,
        expense_date=expense_date,
        due_date=due_date,
        reference=reference,
        notes=notes,
        created_by=user
    )

    return expense


@transaction.atomic
def record_expense_payment(
    *,
    expense,
    payment_data,
    user
):
    expense = Expense.objects.select_for_update().get(
        pk=expense.pk
    )

    if expense.status != 'RECORDED':
        raise ValidationError(
            'Payments cannot be recorded against a voided expense.'
        )

    amount = Decimal(str(payment_data['amount']))

    if amount <= 0:
        raise ValidationError(
            'Payment amount must be greater than zero.'
        )

    if amount > expense.balance_due:
        raise ValidationError(
            f'Payment exceeds the outstanding balance of '
            f'{expense.balance_due}.'
        )

    payment = ExpensePayment.objects.create(
        expense=expense,
        amount=amount,
        payment_method=payment_data['payment_method'],
        payment_date=payment_data['payment_date'],
        reference=payment_data.get('reference', ''),
        notes=payment_data.get('notes', ''),
        received_by=user
    )

    return payment


@transaction.atomic
def void_expense(*, expense):
    expense = Expense.objects.select_for_update().get(
        pk=expense.pk
    )

    if expense.status == 'VOID':
        raise ValidationError('This expense is already voided.')

    if expense.payments.exists():
        raise ValidationError(
            'An expense with recorded payments cannot be voided. '
            'A reversal workflow will be needed for paid expenses.'
        )

    expense.status = 'VOID'
    expense.save(update_fields=['status', 'updated_at'])

    return expense