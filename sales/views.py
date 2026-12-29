
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods

from businesses.models import BusinessMembership

from .models import Customer, Sale, SaleItem, SalePayment
from inventory.models import StockBatch
from .forms import (
    CustomerForm,
    SaleForm,
    SaleItemFormSet,
    SalePaymentForm,
)
from .services import (
    complete_sale,
    record_sale_payment,
    cancel_draft_sale,
    recalculate_sale_totals,
)


def get_membership(request, business_id):
    return get_object_or_404(
        BusinessMembership.objects.select_related('business'),
        business_id=business_id,
        user=request.user,
        is_active=True,
        business__is_active=True
    )


@login_required
def sales_dashboard(request, business_id):

    membership = get_membership(request, business_id)
    business = membership.business

    sales = Sale.objects.filter(
        business=business,
        status='COMPLETED'
    )

    today = timezone.localdate()

    today_sales = sales.filter(sale_date=today)

    total_revenue = (
        sales.aggregate(total=Sum('total_amount'))['total']
        or Decimal('0.00')
    )

    today_revenue = (
        today_sales.aggregate(total=Sum('total_amount'))['total']
        or Decimal('0.00')
    )

    payments = SalePayment.objects.filter(
        sale__business=business,
        sale__status='COMPLETED'
    )

    total_received = (
        payments.aggregate(total=Sum('amount'))['total']
        or Decimal('0.00')
    )

    completed_sales = sales.prefetch_related(
        'payments'
    )

    outstanding_balance = sum(
        (sale.balance_due for sale in completed_sales),
        Decimal('0.00')
    )

    context = {
        'business': business,
        'membership': membership,

        'total_sales': sales.count(),
        'today_transactions': today_sales.count(),

        'total_revenue': total_revenue,
        'today_revenue': today_revenue,
        'total_received': total_received,
        'outstanding_balance': outstanding_balance,

        'recent_sales': Sale.objects.filter(
            business=business
        ).select_related(
            'customer',
            'created_by'
        ).prefetch_related(
            'payments'
        ).order_by('-created_at')[:8],

        'recent_customers': Customer.objects.filter(
            business=business,
            is_active=True
        ).order_by('-created_at')[:5],
    }

    return render(
        request,
        'sales/dashboard.html',
        context
    )


@login_required
def sale_list(request, business_id):

    membership = get_membership(request, business_id)
    business = membership.business

    sales = Sale.objects.filter(
        business=business
    ).select_related(
        'customer',
        'created_by'
    ).prefetch_related(
        'payments'
    )

    search = request.GET.get('q', '').strip()
    status = request.GET.get('status', '').strip()

    if search:
        sales = sales.filter(
            Q(sale_number__icontains=search) |
            Q(customer__name__icontains=search) |
            Q(customer__phone__icontains=search)
        )

    valid_statuses = {
        choice[0] for choice in Sale.STATUS_CHOICES
    }

    if status in valid_statuses:
        sales = sales.filter(status=status)

    context = {
        'business': business,
        'membership': membership,
        'sales': sales.order_by('-created_at'),
        'search': search,
        'selected_status': status,
        'statuses': Sale.STATUS_CHOICES,
    }

    return render(
        request,
        'sales/sale_list.html',
        context
    )


@login_required
def sale_create(request, business_id):

    membership = get_membership(request, business_id)
    business = membership.business

    if request.method == 'POST':

        form = SaleForm(
            request.POST,
            business=business
        )

        formset = SaleItemFormSet(
            request.POST,
            business=business,
            prefix='items'
        )

        if form.is_valid() and formset.is_valid():

            try:
                with transaction.atomic():

                    sale = form.save(commit=False)
                    sale.business = business
                    sale.created_by = request.user
                    sale.status = 'DRAFT'
                    sale.save()

                    for item_form in formset:

                        if not item_form.cleaned_data:
                            continue

                        if item_form.cleaned_data.get('DELETE'):
                            continue

                        product = item_form.cleaned_data['product']

                        if product.business_id != business.id:
                            raise ValidationError(
                                'A selected product does not belong to this business.'
                            )

                        SaleItem.objects.create(
                            sale=sale,
                            product=product,
                            product_name=product.name,
                            product_sku=product.sku,
                            unit=product.unit,
                            quantity=item_form.cleaned_data['quantity'],
                            unit_price=item_form.cleaned_data['unit_price'],
                            batch=item_form.cleaned_data.get('batch'),
                            unit_cost=(item_form.cleaned_data['batch'].unit_cost if item_form.cleaned_data.get('batch') else product.cost_price),
                            discount_amount=(
                                item_form.cleaned_data.get('discount_amount')
                                or Decimal('0.00')
                            )
                        )

                    recalculate_sale_totals(sale)

                messages.success(
                    request,
                    f'Draft sale {sale.sale_number} created successfully.'
                )

                return redirect(
                    'sales:sale_detail',
                    business_id=business.id,
                    sale_id=sale.id
                )

            except (ValidationError, ValueError) as error:
                form.add_error(None, str(error))

    else:
        form = SaleForm(business=business)

        formset = SaleItemFormSet(
            business=business,
            prefix='items'
        )

    return render(
        request,
        'sales/sale_form.html',
        {
            'business': business,
            'membership': membership,
            'form': form,
            'formset': formset,
            'available_batches': StockBatch.objects.filter(business=business, remaining_quantity__gt=0).select_related('product').order_by('product__name', 'received_at'),
        }
    )


@login_required
def sale_detail(request, business_id, sale_id):

    membership = get_membership(request, business_id)
    business = membership.business

    sale = get_object_or_404(
        Sale.objects.select_related(
            'customer',
            'created_by',
            'completed_by'
        ).prefetch_related(
            'items__product',
            'items__batch',
            'payments__received_by'
        ),
        id=sale_id,
        business=business
    )

    return render(
        request,
        'sales/sale_detail.html',
        {
            'business': business,
            'membership': membership,
            'sale': sale,
            'items': sale.items.all(),
            'payments': sale.payments.all(),
        }
    )


@login_required
@require_POST
def sale_complete(request, business_id, sale_id):

    membership = get_membership(request, business_id)
    business = membership.business

    sale = get_object_or_404(
        Sale,
        id=sale_id,
        business=business
    )

    try:
        complete_sale(
            sale=sale,
            user=request.user
        )

        messages.success(
            request,
            f'Sale {sale.sale_number} completed successfully. '
            'Inventory has been updated.'
        )

    except ValidationError as error:
        messages.error(request, str(error))

    return redirect(
        'sales:sale_detail',
        business_id=business.id,
        sale_id=sale.id
    )


@login_required
@require_http_methods(['GET', 'POST'])
def sale_payment(request, business_id, sale_id):

    membership = get_membership(request, business_id)
    business = membership.business

    sale = get_object_or_404(
        Sale.objects.prefetch_related('payments'),
        id=sale_id,
        business=business
    )

    if sale.status != 'COMPLETED':
        messages.error(
            request,
            'Complete the sale before recording a payment.'
        )

        return redirect(
            'sales:sale_detail',
            business_id=business.id,
            sale_id=sale.id
        )

    if sale.balance_due <= 0:
        messages.info(
            request,
            'This sale has already been fully paid.'
        )

        return redirect(
            'sales:sale_detail',
            business_id=business.id,
            sale_id=sale.id
        )

    if request.method == 'POST':

        form = SalePaymentForm(request.POST)

        if form.is_valid():

            try:
                payment = record_sale_payment(
                    sale=sale,
                    payment_data=form.cleaned_data,
                    user=request.user
                )

                messages.success(
                    request,
                    f'Payment of {payment.amount} recorded successfully.'
                )

                return redirect(
                    'sales:sale_detail',
                    business_id=business.id,
                    sale_id=sale.id
                )

            except ValidationError as error:
                form.add_error(None, str(error))

    else:
        form = SalePaymentForm()

    return render(
        request,
        'sales/payment_form.html',
        {
            'business': business,
            'membership': membership,
            'sale': sale,
            'form': form,
        }
    )


@login_required
@require_POST
def sale_cancel(request, business_id, sale_id):

    membership = get_membership(request, business_id)
    business = membership.business

    sale = get_object_or_404(
        Sale,
        id=sale_id,
        business=business
    )

    try:
        cancel_draft_sale(
            sale=sale,
            user=request.user
        )

        messages.success(
            request,
            f'Draft sale {sale.sale_number} cancelled.'
        )

    except ValidationError as error:
        messages.error(request, str(error))

    return redirect(
        'sales:sale_detail',
        business_id=business.id,
        sale_id=sale.id
    )


@login_required
def customer_list(request, business_id):

    membership = get_membership(request, business_id)
    business = membership.business

    customers = Customer.objects.filter(
        business=business,
        is_active=True
    ).order_by('name')

    search = request.GET.get('q', '').strip()

    if search:
        customers = customers.filter(
            Q(name__icontains=search) |
            Q(phone__icontains=search) |
            Q(email__icontains=search)
        )

    return render(
        request,
        'sales/customer_list.html',
        {
            'business': business,
            'membership': membership,
            'customers': customers,
            'search': search,
        }
    )


@login_required
@require_http_methods(['GET', 'POST'])
def customer_create(request, business_id):

    membership = get_membership(request, business_id)
    business = membership.business

    if request.method == 'POST':

        form = CustomerForm(request.POST)

        if form.is_valid():

            customer = form.save(commit=False)
            customer.business = business
            customer.save()

            messages.success(
                request,
                'Customer added successfully.'
            )

            return redirect(
                'sales:customer_list',
                business_id=business.id
            )

    else:
        form = CustomerForm()

    return render(
        request,
        'sales/customer_form.html',
        {
            'business': business,
            'membership': membership,
            'form': form,
        }
    )


@login_required
def customer_detail(request, business_id, customer_id):

    membership = get_membership(request, business_id)
    business = membership.business

    customer = get_object_or_404(
        Customer,
        id=customer_id,
        business=business
    )

    sales = customer.sales.select_related(
        'created_by'
    ).prefetch_related(
        'payments'
    ).order_by('-created_at')

    return render(
        request,
        'sales/customer_detail.html',
        {
            'business': business,
            'membership': membership,
            'customer': customer,
            'sales': sales,
        }
    )
