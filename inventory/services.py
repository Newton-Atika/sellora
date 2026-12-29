from decimal import Decimal
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from .models import Product, StockMovement, StockBatch, StockBatchAllocation


@transaction.atomic
def create_stock_movement(*, business, product, direction, movement_type,
                          quantity, user, unit_cost=None, reference='',
                          notes='', batch=None):
    """Write a ledger movement and keep batch balances in sync.

    IN movements create a new, separately traceable batch. OUT movements
    either consume the explicitly selected batch or automatically allocate
    oldest available batches first (FIFO) for non-checkout workflows.
    """
    product = Product.objects.select_for_update().get(
        pk=product.pk, business=business, is_active=True
    )
    if not product.track_stock:
        raise ValidationError('Stock tracking is disabled for this product.')
    quantity = Decimal(str(quantity))
    if quantity <= 0:
        raise ValidationError('Quantity must be greater than zero.')
    if direction not in ('IN', 'OUT'):
        raise ValidationError('Invalid stock direction.')

    if direction == 'IN':
        if batch is not None:
            raise ValidationError('A new incoming movement cannot use an existing batch.')
        cost = Decimal(str(product.cost_price if unit_cost is None else unit_cost))
        if cost < 0:
            raise ValidationError('Unit cost cannot be negative.')
        movement = StockMovement.objects.create(
            business=business, product=product, direction='IN',
            movement_type=movement_type, quantity=quantity, unit_cost=cost,
            reference=reference, notes=notes, created_by=user
        )
        StockBatch.objects.create(
            business=business, product=product, source_movement=movement,
            batch_number=f'BT-{uuid4().hex[:12].upper()}', unit_cost=cost,
            received_quantity=quantity, remaining_quantity=quantity,
            notes=notes[:255]
        )
        # Keep product cost as the latest incoming cost for catalogue defaults;
        # actual COGS always comes from the selected batch.
        product.cost_price = cost
        product.save(update_fields=['cost_price', 'updated_at'])
        return movement

    available = StockBatch.objects.filter(
        business=business, product=product, remaining_quantity__gt=0
    )
    if batch is not None:
        selected = StockBatch.objects.select_for_update().filter(
            pk=batch.pk, business=business, product=product,
            remaining_quantity__gt=0
        ).first()
        if selected is None:
            raise ValidationError('The selected batch is unavailable or belongs to another product.')
        if quantity > selected.remaining_quantity:
            raise ValidationError(
                f'Insufficient quantity in selected batch. Available: {selected.remaining_quantity} {product.unit}.'
            )
        allocations = [(selected, quantity)]
    else:
        batches = list(available.select_for_update().order_by('received_at', 'id'))
        balance = sum((b.remaining_quantity for b in batches), Decimal('0.000'))
        if quantity > balance:
            raise ValidationError(
                f'Insufficient stock. Available: {balance} {product.unit}.'
            )
        allocations = []
        needed = quantity
        for layer in batches:
            take = min(layer.remaining_quantity, needed)
            if take > 0:
                allocations.append((layer, take))
                needed -= take
            if needed == 0:
                break

    total_cost = sum((q * b.unit_cost for b, q in allocations), Decimal('0.00'))
    effective_cost = (total_cost / quantity).quantize(Decimal('0.01'))
    movement = StockMovement.objects.create(
        business=business, product=product, direction='OUT',
        movement_type=movement_type, quantity=quantity,
        unit_cost=(Decimal(str(unit_cost)) if batch is not None and unit_cost is not None else effective_cost),
        reference=reference, notes=notes, created_by=user
    )
    for layer, take in allocations:
        layer.remaining_quantity -= take
        layer.save(update_fields=['remaining_quantity'])
        StockBatchAllocation.objects.create(
            movement=movement, batch=layer, quantity=take,
            unit_cost=layer.unit_cost
        )
    return movement
