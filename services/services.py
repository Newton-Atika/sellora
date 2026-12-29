
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from inventory.models import Product
from inventory.services import create_stock_movement

from .models import (
    Service,
    ServiceMaterial,
    ServiceSale,
    ServiceSaleItem,
    ServiceSaleMaterial,
    ServiceSalePayment,
)


MONEY = Decimal('0.01')


def money(value):
    return Decimal(str(value)).quantize(
        MONEY,
        rounding=ROUND_HALF_UP
    )


@transaction.atomic
def create_service(
    *,
    business,
    name,
    price,
    user,
    code='',
    category='',
    description='',
    estimated_cost=Decimal('0.00'),
):
    price = money(price)
    estimated_cost = money(estimated_cost)

    if price <= 0:
        raise ValidationError('Service price must be greater than zero.')

    if estimated_cost < 0:
        raise ValidationError('Estimated cost cannot be negative.')

    return Service.objects.create(
        business=business,
        name=name.strip(),
        code=code.strip(),
        category=category.strip(),
        description=description.strip(),
        price=price,
        estimated_cost=estimated_cost,
        created_by=user,
    )


@transaction.atomic
def update_service_materials(*, service, materials):
    """
    Replace the default material list for a service.

    materials format:
    [
        {'product_id': 1, 'quantity': Decimal('2')},
        {'product_id': 2, 'quantity': Decimal('1')},
    ]
    """

    service = Service.objects.select_for_update().get(
        pk=service.pk,
        business=service.business
    )

    if service.sale_items.filter(
        service_sale__status='COMPLETED'
    ).exists():
        # Historical transactions are protected by their snapshots.
        # The current recipe can still be updated for future transactions.
        pass

    new_materials = []

    for item in materials:
        product = Product.objects.filter(
            pk=item['product_id'],
            business=service.business,
            is_active=True,
            track_stock=True,
        ).first()

        if not product:
            raise ValidationError(
                'One of the selected inventory products is unavailable '
                'or does not belong to this business.'
            )

        quantity = Decimal(str(item['quantity']))

        if quantity <= 0:
            raise ValidationError(
                'Material quantities must be greater than zero.'
            )

        new_materials.append(
            ServiceMaterial(
                service=service,
                product=product,
                quantity=quantity,
            )
        )

    product_ids = [item.product_id for item in new_materials]

    if len(product_ids) != len(set(product_ids)):
        raise ValidationError(
            'A material can only appear once in a service recipe.'
        )

    ServiceMaterial.objects.filter(service=service).delete()
    ServiceMaterial.objects.bulk_create(new_materials)


@transaction.atomic
def create_service_sale(
    *,
    business,
    items,
    user,
    customer_name='',
    customer_phone='',
    service_date=None,
    discount=Decimal('0.00'),
    notes='',
    reference='',
):
    """
    Create a draft service transaction.

    items format:
    [
        {'service_id': 1, 'quantity': Decimal('2'), 'unit_price': 500},
    ]

    Inventory is not deducted until the transaction is completed.
    """

    if not items:
        raise ValidationError('Add at least one service.')

    discount = money(discount)

    if discount < 0:
        raise ValidationError('Discount cannot be negative.')

    sale = ServiceSale.objects.create(
        business=business,
        reference=reference.strip(),
        customer_name=customer_name.strip(),
        customer_phone=customer_phone.strip(),
        service_date=service_date or timezone.localdate(),
        discount=Decimal('0.00'),
        total_amount=Decimal('0.00'),
        created_by=user,
        notes=notes.strip(),
    )

    subtotal = Decimal('0.00')

    for item in items:
        service = Service.objects.filter(
            pk=item['service_id'],
            business=business,
            is_active=True,
        ).first()

        if not service:
            raise ValidationError(
                'A selected service is unavailable.'
            )

        quantity = Decimal(str(item['quantity']))
        unit_price = money(
            item.get('unit_price', service.price)
        )

        if quantity <= 0:
            raise ValidationError(
                'Service quantity must be greater than zero.'
            )

        if unit_price < 0:
            raise ValidationError(
                'Service price cannot be negative.'
            )

        line_total = money(quantity * unit_price)
        subtotal += line_total

        ServiceSaleItem.objects.create(
            service_sale=sale,
            service=service,
            service_name=service.name,
            quantity=quantity,
            unit_price=unit_price,
            unit_cost=service.estimated_cost,
            discount=Decimal('0.00'),
            line_total=line_total,
        )

    subtotal = money(subtotal)

    if discount > subtotal:
        raise ValidationError(
            'The discount cannot exceed the subtotal.'
        )

    sale.subtotal = subtotal
    sale.discount = discount
    sale.total_amount = money(subtotal - discount)
    sale.save(
        update_fields=[
            'subtotal',
            'discount',
            'total_amount',
            'updated_at',
        ]
    )

    return sale


@transaction.atomic
def complete_service_sale(*, sale):
    """
    Complete a service transaction and deduct configured materials.

    Stock movements and transaction completion happen atomically.
    """

    sale = ServiceSale.objects.select_for_update().get(
        pk=sale.pk,
        business=sale.business
    )

    if sale.status != 'DRAFT':
        raise ValidationError(
            'Only draft service transactions can be completed.'
        )

    items = list(
        sale.items.select_related('service').prefetch_related(
            'service__materials__product'
        )
    )

    if not items:
        raise ValidationError(
            'This transaction has no service items.'
        )

    for item in items:
        material_rows = list(item.service.materials.all())

        for material in material_rows:
            product = Product.objects.select_for_update().filter(
                pk=material.product_id,
                business=sale.business,
                is_active=True,
                track_stock=True,
            ).first()

            if not product:
                raise ValidationError(
                    f'{material.product.name} is unavailable in inventory.'
                )

            required_quantity = (
                material.quantity * item.quantity
            )

            movement = create_stock_movement(
                business=sale.business,
                product=product,
                direction='OUT',
                movement_type='SERVICE',
                quantity=required_quantity,
                user=sale.created_by,
                reference=sale.reference or f'SERVICE-{sale.pk}',
                notes=f'Materials consumed for {item.service_name}',
            )
            allocated_cost = money(sum(
                (allocation.quantity * allocation.unit_cost
                 for allocation in movement.batch_allocations.all()),
                Decimal('0.00')
            ))
            unit_cost = money(allocated_cost / required_quantity)
            ServiceSaleMaterial.objects.create(
                service_sale_item=item,
                product=product,
                product_name=product.name,
                quantity=required_quantity,
                unit_cost=unit_cost,
                total_cost=allocated_cost,
            )

    sale.status = 'COMPLETED'
    sale.completed_at = timezone.now()
    sale.save(
        update_fields=['status', 'completed_at', 'updated_at']
    )

    return sale


@transaction.atomic
def record_service_payment(*, sale, payment_data, user):
    sale = ServiceSale.objects.select_for_update().get(
        pk=sale.pk,
        business=sale.business
    )

    if sale.status != 'COMPLETED':
        raise ValidationError(
            'Payments can only be recorded for completed service transactions.'
        )

    amount = money(payment_data['amount'])

    if amount <= 0:
        raise ValidationError(
            'Payment amount must be greater than zero.'
        )

    paid = sale.payments.aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')

    balance = sale.total_amount - paid

    if amount > balance:
        raise ValidationError(
            f'Payment exceeds the outstanding balance of {balance}.'
        )

    return ServiceSalePayment.objects.create(
        service_sale=sale,
        amount=amount,
        payment_method=payment_data['payment_method'],
        payment_date=payment_data.get(
            'payment_date',
            timezone.localdate()
        ),
        reference=payment_data.get('reference', ''),
        notes=payment_data.get('notes', ''),
        received_by=user,
    )


@transaction.atomic
def cancel_service_sale(*, sale):
    sale = ServiceSale.objects.select_for_update().get(
        pk=sale.pk,
        business=sale.business
    )

    if sale.status != 'DRAFT':
        raise ValidationError(
            'Only draft service transactions can be cancelled. '
            'Completed transactions require a reversal workflow.'
        )

    if sale.payments.exists():
        raise ValidationError(
            'A transaction with payments cannot be cancelled.'
        )

    sale.status = 'CANCELLED'
    sale.save(update_fields=['status', 'updated_at'])

    return sale
