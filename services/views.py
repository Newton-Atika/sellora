
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import Sum, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from businesses.models import Business, BusinessMembership

from .models import Service, ServiceSale
from .forms import (
    ServiceForm,
    ServiceMaterialFormSet,
    ServiceSaleForm,
    ServiceSaleItemFormSet,
    ServicePaymentForm,
)
from .services import (
    create_service_sale,
    complete_service_sale,
    record_service_payment,
    cancel_service_sale,
)


def get_business_for_user(request, business_id):
    """
    Confirm that the logged-in user has an active membership
    in the requested business.
    """
    membership = get_object_or_404(
        BusinessMembership,
        business_id=business_id,
        user=request.user,
        is_active=True,
    )

    business = get_object_or_404(
        Business,
        pk=business_id,
        is_active=True,
    )

    return business, membership


# ==========================================================
# SERVICE DASHBOARD
# ==========================================================

@login_required
def service_dashboard(request, business_id):
    business, membership = get_business_for_user(
        request, business_id
    )

    sales = ServiceSale.objects.filter(
        business=business,
        status='COMPLETED',
    )

    total_revenue = sales.aggregate(
        total=Sum('total_amount')
    )['total'] or Decimal('0.00')

    total_collected = sales.aggregate(
        total=Sum('payments__amount')
    )['total'] or Decimal('0.00')

    total_services = Service.objects.filter(
        business=business,
        is_active=True,
    ).count()

    total_transactions = sales.count()

    recent_sales = sales.order_by(
        '-service_date',
        '-created_at',
    )[:8]

    outstanding = total_revenue - total_collected

    context = {
        'business': business,
        'membership': membership,
        'total_revenue': total_revenue,
        'total_collected': total_collected,
        'outstanding': outstanding,
        'total_services': total_services,
        'total_transactions': total_transactions,
        'recent_sales': recent_sales,
    }

    return render(
        request,
        'services/dashboard.html',
        context,
    )


# ==========================================================
# SERVICE LIST
# ==========================================================

@login_required
def service_list(request, business_id):
    business, membership = get_business_for_user(
        request, business_id
    )

    services = Service.objects.filter(
        business=business
    ).annotate(
        transaction_count=Count('sale_items')
    )

    search = request.GET.get('q', '').strip()

    if search:
        services = services.filter(
            Q(name__icontains=search)
            | Q(code__icontains=search)
            | Q(category__icontains=search)
        )

    status = request.GET.get('status')

    if status == 'active':
        services = services.filter(is_active=True)

    elif status == 'inactive':
        services = services.filter(is_active=False)

    return render(
        request,
        'services/service_list.html',
        {
            'business': business,
            'membership': membership,
            'services': services.distinct(),
            'search': search,
            'status': status,
        },
    )


# ==========================================================
# CREATE SERVICE
# ==========================================================

@login_required
def service_create(request, business_id):
    business, membership = get_business_for_user(
        request, business_id
    )

    if request.method == 'POST':
        form = ServiceForm(request.POST)

        if form.is_valid():
            service = form.save(commit=False)
            service.business = business
            service.created_by = request.user

            try:
                service.save()

                messages.success(
                    request,
                    'Service created successfully.',
                )

                return redirect(
                    'services:service_detail',
                    business_id=business.id,
                    service_id=service.id,
                )

            except IntegrityError:
                form.add_error(
                    None,
                    'A service with this name or code already exists.',
                )

    else:
        form = ServiceForm()

    return render(
        request,
        'services/service_form.html',
        {
            'business': business,
            'membership': membership,
            'form': form,
            'page_title': 'Add service',
            'button_text': 'Create service',
        },
    )


# ==========================================================
# EDIT SERVICE
# ==========================================================

@login_required
def service_edit(request, business_id, service_id):
    business, membership = get_business_for_user(
        request, business_id
    )

    service = get_object_or_404(
        Service,
        pk=service_id,
        business=business,
    )

    if request.method == 'POST':
        form = ServiceForm(
            request.POST,
            instance=service,
        )

        material_formset = ServiceMaterialFormSet(
            request.POST,
            instance=service,
            prefix='materials',
            form_kwargs={'business': business},
        )

        if form.is_valid() and material_formset.is_valid():
            try:
                service = form.save()
                material_formset.save()

                messages.success(
                    request,
                    'Service and inventory materials updated.',
                )

                return redirect(
                    'services:service_detail',
                    business_id=business.id,
                    service_id=service.id,
                )

            except (IntegrityError, ValidationError) as exc:
                form.add_error(None, str(exc))

    else:
        form = ServiceForm(instance=service)

        material_formset = ServiceMaterialFormSet(
            instance=service,
            prefix='materials',
            form_kwargs={'business': business},
        )

    return render(
        request,
        'services/service_form.html',
        {
            'business': business,
            'membership': membership,
            'service': service,
            'form': form,
            'material_formset': material_formset,
            'page_title': 'Edit service',
            'button_text': 'Save changes',
        },
    )


# ==========================================================
# SERVICE DETAILS
# ==========================================================

@login_required
def service_detail(request, business_id, service_id):
    business, membership = get_business_for_user(
        request, business_id
    )

    service = get_object_or_404(
        Service.objects.prefetch_related(
            'materials__product',
            'sale_items__service_sale',
        ),
        pk=service_id,
        business=business,
    )

    recent_items = service.sale_items.filter(
        service_sale__status='COMPLETED'
    ).select_related(
        'service_sale'
    ).order_by(
        '-service_sale__service_date'
    )[:10]

    # Estimated profit margin per service unit.
    # This is based on the estimated cost entered in the service catalogue.
    service_price = service.price or Decimal('0.00')
    estimated_cost = service.estimated_cost or Decimal('0.00')

    estimated_margin = service_price - estimated_cost

    # Margin percentage, protected against division by zero.
    if service_price > 0:
        estimated_margin_percentage = (
            estimated_margin / service_price
        ) * Decimal('100')
    else:
        estimated_margin_percentage = Decimal('0.00')

    context = {
        'business': business,
        'membership': membership,
        'service': service,
        'recent_items': recent_items,
        'estimated_margin': estimated_margin,
        'estimated_margin_percentage': estimated_margin_percentage,
    }

    return render(
        request,
        'services/service_detail.html',
        context,
    )


# ==========================================================
# SERVICE SALES LIST
# ==========================================================

@login_required
def service_sale_list(request, business_id):
    business, membership = get_business_for_user(
        request, business_id
    )

    sales = ServiceSale.objects.filter(
        business=business
    ).prefetch_related(
        'items',
        'payments',
    )

    search = request.GET.get('q', '').strip()

    if search:
        sales = sales.filter(
            Q(reference__icontains=search)
            | Q(customer_name__icontains=search)
            | Q(customer_phone__icontains=search)
        )

    status = request.GET.get('status')

    if status in ['DRAFT', 'COMPLETED', 'CANCELLED']:
        sales = sales.filter(status=status)

    return render(
        request,
        'services/service_sale_list.html',
        {
            'business': business,
            'membership': membership,
            'sales': sales.distinct(),
            'search': search,
            'status': status,
        },
    )


# ==========================================================
# CREATE SERVICE SALE
# ==========================================================

@login_required
def service_sale_create(request, business_id):
    business, membership = get_business_for_user(
        request, business_id
    )

    if request.method == 'POST':
        form = ServiceSaleForm(request.POST)

        item_formset = ServiceSaleItemFormSet(
            request.POST,
            prefix='items',
            form_kwargs={'business': business},
        )

        if form.is_valid() and item_formset.is_valid():
            items = []

            for item_form in item_formset:
                data = item_form.cleaned_data

                if not data or data.get('DELETE'):
                    continue

                if not data.get('service'):
                    continue

                items.append({
                    'service_id': data['service'].id,
                    'quantity': data['quantity'],
                    'unit_price': (
                        data['unit_price']
                        if data.get('unit_price') is not None
                        else data['service'].price
                    ),
                })

            try:
                sale = create_service_sale(
                    business=business,
                    items=items,
                    user=request.user,
                    customer_name=form.cleaned_data['customer_name'],
                    customer_phone=form.cleaned_data['customer_phone'],
                    service_date=form.cleaned_data['service_date'],
                    discount=form.cleaned_data.get('discount') or 0,
                    notes=form.cleaned_data['notes'],
                    reference=form.cleaned_data['reference'],
                )

                messages.success(
                    request,
                    'Service transaction saved as a draft. '
                    'Complete it when the service has been delivered.',
                )

                return redirect(
                    'services:service_sale_detail',
                    business_id=business.id,
                    sale_id=sale.id,
                )

            except (ValidationError, IntegrityError) as exc:
                form.add_error(None, str(exc))

    else:
        form = ServiceSaleForm(
            initial={
                'service_date': timezone.localdate(),
            }
        )

        item_formset = ServiceSaleItemFormSet(
            prefix='items',
            form_kwargs={'business': business},
        )

    return render(
        request,
        'services/service_sale_form.html',
        {
            'business': business,
            'membership': membership,
            'form': form,
            'item_formset': item_formset,
        },
    )


# ==========================================================
# SERVICE SALE DETAILS
# ==========================================================

@login_required
def service_sale_detail(request, business_id, sale_id):
    business, membership = get_business_for_user(
        request, business_id
    )

    sale = get_object_or_404(
        ServiceSale.objects.prefetch_related(
            'items__materials_used',
            'payments',
        ),
        pk=sale_id,
        business=business,
    )

    return render(
        request,
        'services/service_sale_detail.html',
        {
            'business': business,
            'membership': membership,
            'sale': sale,
        },
    )


# ==========================================================
# COMPLETE SERVICE SALE
# ==========================================================

@login_required
def service_sale_complete(request, business_id, sale_id):
    business, membership = get_business_for_user(
        request, business_id
    )

    sale = get_object_or_404(
        ServiceSale,
        pk=sale_id,
        business=business,
    )

    if request.method != 'POST':
        return redirect(
            'services:service_sale_detail',
            business_id=business.id,
            sale_id=sale.id,
        )

    try:
        complete_service_sale(sale=sale)

        messages.success(
            request,
            'Service transaction completed successfully.',
        )

    except (ValidationError, IntegrityError) as exc:
        messages.error(request, str(exc))

    return redirect(
        'services:service_sale_detail',
        business_id=business.id,
        sale_id=sale.id,
    )


# ==========================================================
# RECORD SERVICE PAYMENT
# ==========================================================

@login_required
def service_sale_payment(request, business_id, sale_id):
    business, membership = get_business_for_user(
        request, business_id
    )

    sale = get_object_or_404(
        ServiceSale,
        pk=sale_id,
        business=business,
    )

    if request.method == 'POST':
        form = ServicePaymentForm(request.POST)

        if form.is_valid():
            try:
                record_service_payment(
                    sale=sale,
                    payment_data=form.cleaned_data,
                    user=request.user,
                )

                messages.success(
                    request,
                    'Payment recorded successfully.',
                )

                return redirect(
                    'services:service_sale_detail',
                    business_id=business.id,
                    sale_id=sale.id,
                )

            except (ValidationError, IntegrityError) as exc:
                form.add_error(None, str(exc))

    else:
        form = ServicePaymentForm(
            initial={
                'payment_date': timezone.localdate(),
                'amount': sale.balance_due,
            }
        )

    return render(
        request,
        'services/payment_form.html',
        {
            'business': business,
            'membership': membership,
            'sale': sale,
            'form': form,
        },
    )


# ==========================================================
# CANCEL SERVICE SALE
# ==========================================================

@login_required
def service_sale_cancel(request, business_id, sale_id):
    business, membership = get_business_for_user(
        request, business_id
    )

    sale = get_object_or_404(
        ServiceSale,
        pk=sale_id,
        business=business,
    )

    if request.method == 'POST':
        try:
            cancel_service_sale(sale=sale)

            messages.success(
                request,
                'Draft service transaction cancelled.',
            )

        except (ValidationError, IntegrityError) as exc:
            messages.error(request, str(exc))

    return redirect(
        'services:service_sale_detail',
        business_id=business.id,
        sale_id=sale.id,
    )
