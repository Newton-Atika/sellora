from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from inventory.services import create_stock_movement
from inventory.models import StockBatch
from .models import Sale, SaleItem, SalePayment


def recalculate_sale_totals(sale):
    subtotal=Decimal('0.00'); discount_total=Decimal('0.00')
    for item in sale.items.all():
        subtotal += item.gross_line_total; discount_total += item.discount_amount
    sale.subtotal=subtotal; sale.discount_total=discount_total
    sale.tax_total=Decimal('0.00')
    sale.total_amount=subtotal-discount_total+sale.tax_total
    if sale.total_amount<0: raise ValidationError('Sale total cannot be negative.')
    sale.save(update_fields=['subtotal','discount_total','tax_total','total_amount','updated_at'])
    return sale


@transaction.atomic
def complete_sale(*, sale, user):
    sale=Sale.objects.select_for_update().get(pk=sale.pk,business=sale.business)
    if sale.status!='DRAFT': raise ValidationError('Only draft sales can be completed.')
    items=list(SaleItem.objects.select_related('product','batch').filter(sale=sale).order_by('id'))
    if not items: raise ValidationError('A sale must contain at least one item.')
    if sale.customer_id and sale.customer.business_id!=sale.business_id:
        raise ValidationError('This customer does not belong to this business.')
    recalculate_sale_totals(sale)
    if sale.total_amount<=0: raise ValidationError('Sale total must be greater than zero.')

    # Lock products and batches in a deterministic order before deductions.
    product_ids=sorted({item.product_id for item in items if item.product.track_stock})
    from inventory.models import Product
    locked_products={p.id:p for p in Product.objects.select_for_update().filter(id__in=product_ids).order_by('id')}
    batch_ids=sorted({item.batch_id for item in items if item.batch_id})
    locked_batches={b.id:b for b in StockBatch.objects.select_for_update().filter(id__in=batch_ids).order_by('id')}

    for item in items:
        product=locked_products.get(item.product_id, item.product)
        if product.business_id!=sale.business_id: raise ValidationError(f'{item.product_name} does not belong to this business.')
        if not product.is_active: raise ValidationError(f'{item.product_name} is no longer active.')
        if product.track_stock:
            batch=locked_batches.get(item.batch_id)
            if batch is None or batch.product_id!=product.id or batch.business_id!=sale.business_id:
                raise ValidationError(f'Select a valid stock batch for {item.product_name}.')
            if item.quantity>batch.remaining_quantity:
                raise ValidationError(f'Batch {batch.batch_number} has only {batch.remaining_quantity} {product.unit} remaining. Update the sale quantity or choose another batch.')
            item.unit_cost=batch.unit_cost
            item.save(update_fields=['unit_cost'])
            create_stock_movement(
                business=sale.business, product=product, direction='OUT',
                movement_type='SALE', quantity=item.quantity,
                unit_cost=batch.unit_cost, batch=batch,
                reference=sale.sale_number,
                notes=f'Sale {sale.sale_number} – batch {batch.batch_number}', user=user
            )
        else:
            item.unit_cost=product.cost_price
            item.save(update_fields=['unit_cost'])

    sale.status='COMPLETED'; sale.completed_by=user; sale.completed_at=timezone.now()
    sale.save(update_fields=['status','completed_by','completed_at','updated_at'])
    return sale


@transaction.atomic
def record_sale_payment(*,sale,payment_data,user):
    sale=Sale.objects.select_for_update().get(pk=sale.pk,business=sale.business)
    if sale.status!='COMPLETED': raise ValidationError('Payments can only be recorded against completed sales.')
    amount=Decimal(str(payment_data['amount']))
    if amount<=0: raise ValidationError('Payment amount must be greater than zero.')
    balance=sale.total_amount-sale.amount_paid
    if balance<=0: raise ValidationError('This sale has already been fully paid.')
    if amount>balance: raise ValidationError(f'Payment exceeds the outstanding balance of {balance}.')
    return SalePayment.objects.create(sale=sale,amount=amount,payment_method=payment_data['payment_method'],payment_date=payment_data['payment_date'],reference=payment_data.get('reference',''),notes=payment_data.get('notes',''),received_by=user)


@transaction.atomic
def cancel_draft_sale(*,sale,user):
    sale=Sale.objects.select_for_update().get(pk=sale.pk,business=sale.business)
    if sale.status!='DRAFT': raise ValidationError('Only draft sales can be cancelled. Completed sales require a formal return or reversal.')
    sale.status='CANCELLED'; sale.save(update_fields=['status','updated_at']); return sale
