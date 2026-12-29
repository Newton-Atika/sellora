
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum, Case, When, F, Value, DecimalField
from django.utils import timezone
from inventory.models import Product, StockMovement, StockBatch

from inventory.services import create_stock_movement

from .models import (
    ProductionRecipe,
    RecipeMaterial,
    ProductionBatch,
    ProductionBatchMaterial,
)


ZERO = Decimal('0.00')


def to_decimal(value, field_name):
    try:
        result = Decimal(str(value))
    except Exception:
        raise ValidationError({
            field_name: 'Enter a valid number.'
        })

    if not result.is_finite():
        raise ValidationError({
            field_name: 'Enter a valid finite number.'
        })

    return result


def validate_recipe(recipe, business):
    if recipe.business_id != business.id:
        raise ValidationError('This recipe does not belong to this business.')

    output_product = recipe.product

    if output_product.business_id != business.id:
        raise ValidationError('The finished product belongs to another business.')

    if output_product.product_type != 'finished_good':
        raise ValidationError(
            'The recipe output must be a finished good.'
        )

    if not output_product.track_stock:
        raise ValidationError(
            'Stock tracking must be enabled for the finished product.'
        )

    if not recipe.materials.exists():
        raise ValidationError(
            'Add at least one material to this production recipe.'
        )

    for item in recipe.materials.select_related('product'):
        material = item.product

        if material.business_id != business.id:
            raise ValidationError(
                f'{material.name} does not belong to this business.'
            )

        if material.product_type not in ['raw_material', 'consumable']:
            raise ValidationError(
                f'{material.name} must be a raw material or consumable.'
            )

        if not material.track_stock:
            raise ValidationError(
                f'Stock tracking is disabled for {material.name}.'
            )


@transaction.atomic
def create_production_batch(
    *,
    business,
    recipe,
    planned_quantity,
    production_date,
    user,
    notes=''
):
    """
    Create a draft batch and calculate its planned material requirements.

    No stock is deducted at this stage.
    """

    planned_quantity = to_decimal(
        planned_quantity,
        'planned_quantity'
    )

    if planned_quantity <= 0:
        raise ValidationError(
            'Planned production quantity must be greater than zero.'
        )

    recipe = ProductionRecipe.objects.select_for_update().get(
        pk=recipe.pk,
        business=business,
        is_active=True
    )

    validate_recipe(recipe, business)

    batch = ProductionBatch.objects.create(
        business=business,
        recipe=recipe,
        production_date=production_date or timezone.localdate(),
        planned_quantity=planned_quantity,
        notes=notes,
        created_by=user
    )

    batch.batch_number = f'PB-{batch.pk:06d}'
    batch.save(update_fields=['batch_number'])

    multiplier = planned_quantity / recipe.output_quantity

    recipe_materials = recipe.materials.select_related('product')

    for item in recipe_materials:
        required_quantity = (
            item.quantity * multiplier
        ).quantize(
            Decimal('0.001'),
            rounding=ROUND_HALF_UP
        )

        ProductionBatchMaterial.objects.create(
            batch=batch,
            product=item.product,
            planned_quantity=required_quantity,
            actual_quantity=required_quantity,
            unit_cost=item.product.cost_price
        )

    return batch


def get_stock_balance(*, business, product):
    """
    Calculate current stock from the inventory movement ledger.
    """

    balance = StockMovement.objects.filter(
        business=business,
        product=product
    ).aggregate(
        balance=Sum(
            Case(
                When(direction='IN', then=F('quantity')),
                When(direction='OUT', then=-F('quantity')),
                default=Value(0),
                output_field=DecimalField(
                    max_digits=20,
                    decimal_places=3
                )
            )
        )
    )['balance']

    return balance or Decimal('0.000')


@transaction.atomic
def complete_production_batch(
    *,
    batch,
    produced_quantity,
    user,
    materials_used=None,
    wastage_quantity=0,
    other_cost=0
):
    """
    Complete a production batch.

    1. Deduct actual raw material consumption.
    2. Add finished goods to inventory.
    3. Calculate production cost.
    4. Update finished product's weighted average cost.
    5. Mark the batch completed.

    All operations run in one database transaction.
    """

    batch = ProductionBatch.objects.select_for_update().select_related(
        'business',
        'recipe',
        'recipe__product'
    ).get(pk=batch.pk)

    if batch.status != 'DRAFT':
        raise ValidationError(
            'Only draft production batches can be completed.'
        )

    business = batch.business
    recipe = batch.recipe
    output_product = recipe.product

    validate_recipe(recipe, business)

    produced_quantity = to_decimal(
        produced_quantity,
        'produced_quantity'
    )

    wastage_quantity = to_decimal(
        wastage_quantity,
        'wastage_quantity'
    )

    other_cost = to_decimal(
        other_cost,
        'other_cost'
    )

    if produced_quantity <= 0:
        raise ValidationError(
            'Actual finished quantity must be greater than zero.'
        )

    if wastage_quantity < 0:
        raise ValidationError(
            'Wastage quantity cannot be negative.'
        )

    if other_cost < 0:
        raise ValidationError(
            'Other production costs cannot be negative.'
        )

    materials_used = materials_used or {}

    batch_materials = list(
        batch.materials.select_for_update().select_related('product')
    )

    if not batch_materials:
        raise ValidationError(
            'This batch has no recorded production materials.'
        )

    # Check for unknown material IDs.
    allowed_ids = {str(item.product_id) for item in batch_materials}

    for supplied_id in materials_used.keys():
        if str(supplied_id) not in allowed_ids:
            raise ValidationError(
                'One or more supplied materials do not belong to this batch.'
            )

    total_material_cost = ZERO

    # Deduct consumed materials.
    for item in batch_materials:

        material = Product.objects.select_for_update().get(
            pk=item.product_id,
            business=business,
            is_active=True
        )

        raw_quantity = materials_used.get(
            item.product_id,
            materials_used.get(
                str(item.product_id),
                item.planned_quantity
            )
        )

        actual_quantity = to_decimal(
            raw_quantity,
            'materials_used'
        )

        if actual_quantity <= 0:
            raise ValidationError(
                f'Actual consumption for {material.name} must be greater than zero.'
            )

        if material.product_type not in ['raw_material', 'consumable']:
            raise ValidationError(
                f'{material.name} is not a valid production material.'
            )

        if not material.track_stock:
            raise ValidationError(
                f'Stock tracking is disabled for {material.name}.'
            )

        # Deduct oldest available material batches and use their actual
        # allocated cost, rather than the product's catalogue cost.
        movement = create_stock_movement(
            business=business,
            product=material,
            direction='OUT',
            movement_type='PRODUCTION',
            quantity=actual_quantity,
            reference=batch.batch_number,
            notes=f'Material consumed in production batch {batch.batch_number}',
            user=user
        )
        allocated_cost = sum(
            (allocation.quantity * allocation.unit_cost
             for allocation in movement.batch_allocations.all()),
            ZERO
        ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        material_unit_cost = (allocated_cost / actual_quantity).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )
        line_cost = allocated_cost
        item.actual_quantity = actual_quantity
        item.unit_cost = material_unit_cost
        item.save(update_fields=['actual_quantity', 'unit_cost'])
        total_material_cost += line_cost

    total_material_cost = total_material_cost.quantize(
        Decimal('0.01'),
        rounding=ROUND_HALF_UP
    )

    total_production_cost = (
        total_material_cost + other_cost
    ).quantize(
        Decimal('0.01'),
        rounding=ROUND_HALF_UP
    )

    unit_cost = (
        total_production_cost / produced_quantity
    ).quantize(
        Decimal('0.01'),
        rounding=ROUND_HALF_UP
    )

    # Calculate the existing finished-goods balance before adding output.
    output_product = Product.objects.select_for_update().get(
        pk=output_product.pk,
        business=business,
        is_active=True
    )

    if output_product.product_type != 'finished_good':
        raise ValidationError(
            'The production output must be a finished good.'
        )

    if not output_product.track_stock:
        raise ValidationError(
            'Stock tracking is disabled for the finished product.'
        )

    existing_quantity = get_stock_balance(
        business=business,
        product=output_product
    )

    if existing_quantity < 0:
        raise ValidationError(
            'Finished product has an invalid negative stock balance.'
        )

    # Derive the existing inventory value from the remaining batch layers.
    # Product.cost_price is only a catalogue default and may reflect the
    # latest receipt rather than the actual weighted cost of stock on hand.
    existing_batch_value = StockBatch.objects.filter(
        business=business,
        product=output_product,
        remaining_quantity__gt=0,
    ).aggregate(
        value=Sum(
            F('remaining_quantity') * F('unit_cost'),
            output_field=DecimalField(max_digits=20, decimal_places=2),
        )
    )['value']

    if existing_batch_value is None:
        # Compatibility fallback for legacy stock without batch records.
        existing_batch_value = existing_quantity * (output_product.cost_price or ZERO)

    # Weighted average cost of actual remaining stock plus this production.
    new_quantity = existing_quantity + produced_quantity
    if new_quantity > 0:
        new_average_cost = (
            existing_batch_value + (produced_quantity * unit_cost)
        ) / new_quantity
        new_average_cost = new_average_cost.quantize(
            Decimal('0.01'),
            rounding=ROUND_HALF_UP
        )
    else:
        new_average_cost = unit_cost

    # Add completed goods to inventory.
    create_stock_movement(
        business=business,
        product=output_product,
        direction='IN',
        movement_type='PRODUCTION',
        quantity=produced_quantity,
        unit_cost=unit_cost,
        reference=batch.batch_number,
        notes=f'Finished goods from production batch {batch.batch_number}',
        user=user
    )

    # Update the product cost used by future sales.
    output_product.cost_price = new_average_cost
    output_product.save(update_fields=['cost_price'])

    # Update batch financial and production records.
    batch.produced_quantity = produced_quantity
    batch.wastage_quantity = wastage_quantity
    batch.other_cost = other_cost
    batch.total_material_cost = total_material_cost
    batch.total_production_cost = total_production_cost
    batch.unit_cost = unit_cost
    batch.status = 'COMPLETED'
    batch.completed_at = timezone.now()

    batch.save(
        update_fields=[
            'produced_quantity',
            'wastage_quantity',
            'other_cost',
            'total_material_cost',
            'total_production_cost',
            'unit_cost',
            'status',
            'completed_at',
            'updated_at',
        ]
    )

    return batch


@transaction.atomic
def cancel_production_batch(*, batch):
    """
    Cancel a draft batch.

    Completed batches cannot be cancelled directly because their
    inventory movements must be reversed through an audited process.
    """

    batch = ProductionBatch.objects.select_for_update().get(
        pk=batch.pk
    )

    if batch.status != 'DRAFT':
        raise ValidationError(
            'Only draft production batches can be cancelled.'
        )

    batch.status = 'CANCELLED'
    batch.save(update_fields=['status', 'updated_at'])

    return batch
