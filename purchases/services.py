
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from .models import Purchase, PurchaseItem, SupplierPayment
from inventory.services import create_stock_movement


@transaction.atomic
def receive_purchase(purchase, received_quantities, user):
    """
    Receive quantities against a purchase.

    received_quantities:
        {purchase_item_id: quantity_to_receive}

    Only newly received quantities create stock movements.
    """

    purchase = (
        Purchase.objects
        .select_for_update()
        .get(pk=purchase.pk)
    )

    if purchase.status == 'CANCELLED':
        raise ValidationError(
            'A cancelled purchase cannot receive goods.'
        )

    if purchase.status == 'RECEIVED':
        raise ValidationError(
            'This purchase has already been fully received.'
        )

    if not isinstance(received_quantities, dict):
        raise ValidationError('Received quantities must be supplied as an item-to-quantity mapping.')

    items = list(
        PurchaseItem.objects
        .select_for_update()
        .filter(purchase=purchase)
        .select_related('product')
    )

    if not items:
        raise ValidationError(
            'This purchase has no items.'
        )

    valid_item_ids = {item.pk for item in items}
    supplied_item_ids = set()
    for supplied_id in received_quantities:
        try:
            supplied_item_ids.add(int(supplied_id))
        except (TypeError, ValueError):
            raise ValidationError('One or more purchase item identifiers are invalid.')

    unknown_ids = supplied_item_ids - valid_item_ids
    if unknown_ids:
        raise ValidationError('One or more items do not belong to this purchase.')

    for item in items:

        raw_quantity = received_quantities.get(
            item.id,
            received_quantities.get(str(item.id), Decimal('0'))
        )
        try:
            quantity = Decimal(str(raw_quantity))
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError(f'Enter a valid received quantity for {item.product.name}.')

        if not quantity.is_finite():
            raise ValidationError(f'Received quantity for {item.product.name} must be finite.')

        if quantity < 0:
            raise ValidationError(
                'Received quantity cannot be negative.'
            )

        if quantity == 0:
            continue

        if quantity > item.remaining_quantity:
            raise ValidationError(
                f'Received quantity for {item.product.name} exceeds '
                f'the outstanding quantity of {item.remaining_quantity}.'
            )

        product = item.product

        # Only stock-tracked products generate inventory movements.
        if product.track_stock:

            create_stock_movement(
                business=purchase.business,
                product=product,
                direction='IN',
                movement_type='PURCHASE',
                quantity=quantity,
                unit_cost=item.unit_cost,
                user=user,
                notes=(
                    f'Goods received against purchase {purchase.reference}.'
                )
            )

        item.received_quantity += quantity
        item.save(update_fields=['received_quantity'])

    if all(item.is_fully_received for item in items):
        purchase.status = 'RECEIVED'
    elif any(item.received_quantity > 0 for item in items):
        purchase.status = 'PARTIALLY_RECEIVED'
    else:
        purchase.status = 'ORDERED'

    purchase.save(update_fields=['status', 'updated_at'])

    return purchase


@transaction.atomic
def record_supplier_payment(purchase, payment_data, user):
    """
    Record a payment against a purchase.
    Prevents payments exceeding the outstanding balance.
    """

    purchase = (
        Purchase.objects
        .select_for_update()
        .get(pk=purchase.pk)
    )

    if purchase.status == 'CANCELLED':
        raise ValidationError(
            'Payments cannot be recorded against a cancelled purchase.'
        )

    try:
        amount = Decimal(str(payment_data['amount']))
    except (InvalidOperation, TypeError, ValueError, KeyError):
        raise ValidationError('Enter a valid payment amount.')

    if not amount.is_finite():
        raise ValidationError('Payment amount must be finite.')

    if amount <= 0:
        raise ValidationError(
            'Payment amount must be greater than zero.'
        )

    total_paid = (
        purchase.payments.aggregate(
            total=Sum('amount')
        )['total'] or Decimal('0')
    )

    outstanding = purchase.total_amount - total_paid

    if amount > outstanding:
        raise ValidationError(
            f'The payment exceeds the outstanding balance of {outstanding}.'
        )

    payment = SupplierPayment.objects.create(
        business=purchase.business,
        supplier=purchase.supplier,
        purchase=purchase,
        amount=amount,
        payment_date=payment_data['payment_date'],
        payment_method=payment_data['payment_method'],
        reference=payment_data.get('reference', ''),
        notes=payment_data.get('notes', ''),
        recorded_by=user
    )

    return payment
