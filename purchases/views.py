
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render

from businesses.models import BusinessMembership

from .models import Supplier, Purchase, PurchaseItem
from .forms import (
    SupplierForm,
    PurchaseForm,
    PurchaseItemFormSet,
    PurchaseReceiptFormSet,
    SupplierPaymentForm,
)
from .services import receive_purchase, record_supplier_payment


def get_membership(request, business_id):
    """
    Ensure that the current user has an active membership
    in the requested business.
    """

    return get_object_or_404(
        BusinessMembership.objects.select_related('business'),
        business_id=business_id,
        user=request.user,
        is_active=True,
        business__is_active=True
    )


@login_required
def purchase_dashboard(request, business_id):

    membership = get_membership(request, business_id)
    business = membership.business

    purchases = Purchase.objects.filter(
        business=business
    ).exclude(
        status='CANCELLED'
    )

    suppliers = Supplier.objects.filter(
        business=business,
        is_active=True
    )

    total_purchase_value = sum(
        (
            purchase.total_amount
            for purchase in purchases
        ),
        Decimal('0')
    )

    outstanding_balance = sum(
        (
            purchase.balance_due
            for purchase in purchases
        ),
        Decimal('0')
    )

    context = {
        'business': business,
        'membership': membership,

        'total_purchases': purchases.count(),

        'total_purchase_value': total_purchase_value,

        'outstanding_balance': outstanding_balance,

        'pending_receipts': purchases.filter(
            status__in=[
                'DRAFT',
                'ORDERED',
                'PARTIALLY_RECEIVED'
            ]
        ).count(),

        'supplier_count': suppliers.count(),

        'recent_purchases': purchases.select_related(
            'supplier'
        ).order_by('-created_at')[:8],
    }

    return render(
        request,
        'purchases/dashboard.html',
        context
    )


@login_required
def supplier_list(request, business_id):

    membership = get_membership(request, business_id)
    business = membership.business

    suppliers = Supplier.objects.filter(
        business=business,
        is_active=True
    ).order_by('name')

    return render(
        request,
        'purchases/supplier_list.html',
        {
            'business': business,
            'membership': membership,
            'suppliers': suppliers,
        }
    )


@login_required
def supplier_create(request, business_id):

    membership = get_membership(request, business_id)
    business = membership.business

    if request.method == 'POST':

        form = SupplierForm(request.POST)

        if form.is_valid():

            supplier = form.save(commit=False)
            supplier.business = business

            try:
                with transaction.atomic():
                    supplier.save()

                messages.success(
                    request,
                    'Supplier added successfully.'
                )

                return redirect(
                    'purchases:supplier_list',
                    business_id=business.id
                )

            except IntegrityError:
                form.add_error(
                    'name',
                    'A supplier with this name already exists.'
                )

    else:
        form = SupplierForm()

    return render(
        request,
        'purchases/supplier_form.html',
        {
            'form': form,
            'business': business,
            'page_title': 'Add Supplier',
        }
    )


@login_required
def supplier_detail(request, business_id, supplier_id):

    membership = get_membership(request, business_id)
    business = membership.business

    supplier = get_object_or_404(
        Supplier,
        id=supplier_id,
        business=business
    )

    purchases = supplier.purchases.exclude(
        status='CANCELLED'
    ).order_by('-created_at')

    payments = supplier.payments.select_related(
        'purchase'
    ).order_by('-payment_date')

    return render(
        request,
        'purchases/supplier_detail.html',
        {
            'business': business,
            'membership': membership,
            'supplier': supplier,
            'purchases': purchases,
            'payments': payments,
        }
    )


@login_required
def purchase_list(request, business_id):

    membership = get_membership(request, business_id)
    business = membership.business

    purchases = Purchase.objects.filter(
        business=business
    ).select_related(
        'supplier',
        'created_by'
    ).order_by('-created_at')

    selected_status = request.GET.get('status', '').strip()

    valid_statuses = {
        value for value, label in Purchase.STATUS_CHOICES
    }

    if selected_status in valid_statuses:
        purchases = purchases.filter(
            status=selected_status
        )
    else:
        selected_status = ''

    return render(
        request,
        'purchases/purchase_list.html',
        {
            'business': business,
            'membership': membership,
            'purchases': purchases,
            'selected_status': selected_status,
            'statuses': Purchase.STATUS_CHOICES,
        }
    )


@login_required
def purchase_create(request, business_id):

    membership = get_membership(request, business_id)
    business = membership.business

    if request.method == 'POST':

        form = PurchaseForm(
            request.POST,
            business=business
        )

        formset = PurchaseItemFormSet(
            request.POST,
            business=business,
            prefix='items'
        )

        if form.is_valid() and formset.is_valid():

            try:
                with transaction.atomic():

                    purchase = form.save(commit=False)

                    purchase.business = business
                    purchase.created_by = request.user
                    purchase.status = 'ORDERED'

                    purchase.save()

                    for item_form in formset:

                        if not item_form.cleaned_data:
                            continue

                        if item_form.cleaned_data.get('DELETE'):
                            continue

                        product = item_form.cleaned_data['product']

                        # Additional business ownership check.
                        if product.business_id != business.id:
                            raise ValidationError(
                                'One of the selected products '
                                'does not belong to this business.'
                            )

                        PurchaseItem.objects.create(
                            purchase=purchase,
                            product=product,
                            quantity=item_form.cleaned_data['quantity'],
                            unit_cost=item_form.cleaned_data['unit_cost']
                        )

                messages.success(
                    request,
                    f'Purchase {purchase.reference} created successfully.'
                )

                return redirect(
                    'purchases:purchase_detail',
                    business_id=business.id,
                    purchase_id=purchase.id
                )

            except (ValidationError, IntegrityError) as error:

                if isinstance(error, ValidationError):
                    form.add_error(None, error)
                else:
                    form.add_error(
                        None,
                        'The purchase could not be saved. '
                        'Please check the information and try again.'
                    )

    else:

        form = PurchaseForm(
            business=business
        )

        formset = PurchaseItemFormSet(
            business=business,
            prefix='items'
        )

    return render(
        request,
        'purchases/purchase_form.html',
        {
            'business': business,
            'membership': membership,
            'form': form,
            'formset': formset,
        }
    )


@login_required
def purchase_detail(request, business_id, purchase_id):

    membership = get_membership(request, business_id)
    business = membership.business

    purchase = get_object_or_404(
        Purchase.objects.select_related('supplier'),
        id=purchase_id,
        business=business
    )

    items = purchase.items.select_related(
        'product'
    ).all()

    payments = purchase.payments.order_by(
        '-payment_date',
        '-created_at'
    )

    return render(
        request,
        'purchases/purchase_detail.html',
        {
            'business': business,
            'membership': membership,
            'purchase': purchase,
            'items': items,
            'payments': payments,
        }
    )


@login_required
def receive_purchase_view(request, business_id, purchase_id):

    membership = get_membership(request, business_id)
    business = membership.business

    purchase = get_object_or_404(
        Purchase,
        id=purchase_id,
        business=business
    )

    # Only lines with quantities still outstanding can be received.
    items = list(
        purchase.items.select_related('product').all()
    )

    receivable_items = [
        item for item in items
        if item.remaining_quantity > 0
    ]

    allowed_line_ids = {
        item.id for item in receivable_items
    }

    receive_error = None

    if not receivable_items:

        messages.info(
            request,
            'There are no outstanding quantities to receive.'
        )

        return redirect(
            'purchases:purchase_detail',
            business_id=business.id,
            purchase_id=purchase.id
        )

    if request.method == 'POST':

        formset = PurchaseReceiptFormSet(
            request.POST,
            prefix='receipts'
        )

        if formset.is_valid():

            received_quantities = {}

            for receipt_form in formset:

                line_id = receipt_form.cleaned_data['line_id']
                quantity = receipt_form.cleaned_data['quantity']

                # Prevent receiving against another purchase's line.
                if line_id not in allowed_line_ids:
                    receive_error = (
                        'Invalid purchase item submitted. '
                        'Please refresh the page and try again.'
                    )
                    break

                if line_id in received_quantities:
                    receive_error = (
                        'A purchase item was submitted more than once.'
                    )
                    break

                received_quantities[line_id] = quantity

            # Require the submitted lines to match the outstanding lines.
            if not receive_error:
                if set(received_quantities.keys()) != allowed_line_ids:
                    receive_error = (
                        'The submitted purchase items do not match '
                        'the outstanding items. Please refresh the page.'
                    )

            if not receive_error:

                try:
                    receive_purchase(
                        purchase=purchase,
                        received_quantities=received_quantities,
                        user=request.user
                    )

                    messages.success(
                        request,
                        'Goods received and inventory updated successfully.'
                    )

                    return redirect(
                        'purchases:purchase_detail',
                        business_id=business.id,
                        purchase_id=purchase.id
                    )

                except ValidationError as error:
                    receive_error = str(error)

    else:

        initial = [
            {
                'line_id': item.id,
                'quantity': Decimal('0.000')
            }
            for item in receivable_items
        ]

        formset = PurchaseReceiptFormSet(
            initial=initial,
            prefix='receipts'
        )

    receipt_rows = [
        {
            'item': item,
            'form': receipt_form
        }
        for item, receipt_form in zip(
            receivable_items,
            formset.forms
        )
    ]

    return render(
        request,
        'purchases/receive_purchase.html',
        {
            'business': business,
            'membership': membership,
            'purchase': purchase,
            'items': items,
            'receipt_rows': receipt_rows,
            'formset': formset,
            'receive_error': receive_error,
        }
    )


@login_required
def supplier_payment(request, business_id, purchase_id):

    membership = get_membership(request, business_id)
    business = membership.business

    purchase = get_object_or_404(
        Purchase.objects.select_related('supplier'),
        id=purchase_id,
        business=business
    )

    if purchase.balance_due <= 0:

        messages.info(
            request,
            'This purchase has no outstanding balance.'
        )

        return redirect(
            'purchases:purchase_detail',
            business_id=business.id,
            purchase_id=purchase.id
        )

    if request.method == 'POST':

        form = SupplierPaymentForm(request.POST)

        if form.is_valid():

            try:
                record_supplier_payment(
                    purchase=purchase,
                    payment_data=form.cleaned_data,
                    user=request.user
                )

                messages.success(
                    request,
                    'Supplier payment recorded successfully.'
                )

                return redirect(
                    'purchases:purchase_detail',
                    business_id=business.id,
                    purchase_id=purchase.id
                )

            except ValidationError as error:
                form.add_error(None, error)

    else:

        form = SupplierPaymentForm(
            initial={
                'amount': purchase.balance_due
            }
        )

    return render(
        request,
        'purchases/payment_form.html',
        {
            'business': business,
            'membership': membership,
            'purchase': purchase,
            'form': form,
        }
    )
