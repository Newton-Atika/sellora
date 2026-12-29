from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from businesses.models import BusinessMembership

from .forms import (
    ProductForm, ProductCategoryForm, StockAdjustmentForm
)
from .models import Product, ProductCategory, StockMovement
from .services import create_stock_movement


def get_business_membership(request, business_id):
    return get_object_or_404(
        BusinessMembership.objects.select_related('business'),
        business_id=business_id,
        user=request.user,
        is_active=True,
        business__is_active=True
    )


@login_required
def inventory_dashboard(request, business_id):
    membership = get_business_membership(request, business_id)
    business = membership.business
    products = Product.objects.filter(business=business, is_active=True)

    tracked_products = [p for p in products if p.track_stock]
    low_stock_products = [p for p in tracked_products if p.stock_status == 'low_stock']
    out_of_stock_products = [p for p in tracked_products if p.stock_status == 'out_of_stock']
    stock_value = sum(
        (p.stock_value or Decimal('0') for p in tracked_products),
        Decimal('0')
    )
    recent_movements = (
        StockMovement.objects.filter(business=business)
        .select_related('product', 'created_by').order_by('-created_at')[:10]
    )
    context = {
        'business': business, 'membership': membership,
        'total_products': products.count(),
        'tracked_products': len(tracked_products),
        'low_stock_count': len(low_stock_products),
        'out_of_stock_count': len(out_of_stock_products),
        'stock_value': stock_value,
        'low_stock_products': low_stock_products[:8],
        'out_of_stock_products': out_of_stock_products[:8],
        'recent_movements': recent_movements,
    }
    return render(request, 'inventory/dashboard.html', context)


@login_required
def product_list(request, business_id):
    membership = get_business_membership(request, business_id)
    business = membership.business
    products = (
        Product.objects.filter(business=business, is_active=True)
        .select_related('category').order_by('name')
    )
    search = request.GET.get('q', '').strip()
    product_type = request.GET.get('type', '').strip()
    category_id = request.GET.get('category', '').strip()

    if search:
        products = products.filter(
            Q(name__icontains=search) |
            Q(sku__icontains=search) |
            Q(category__name__icontains=search)
        )
    if product_type:
        products = products.filter(product_type=product_type)
    if category_id.isdigit():
        products = products.filter(category_id=int(category_id))

    product_rows = [
        {'product': p, 'balance': p.stock_balance, 'status': p.stock_status}
        for p in products
    ]
    context = {
        'business': business, 'membership': membership,
        'product_rows': product_rows, 'search': search,
        'selected_type': product_type, 'selected_category': category_id,
        'product_types': Product.PRODUCT_TYPES,
        'categories': ProductCategory.objects.filter(
            business=business, is_active=True
        ),
    }
    return render(request, 'inventory/product_list.html', context)


@login_required
def product_create(request, business_id):
    membership = get_business_membership(request, business_id)
    business = membership.business
    if request.method == 'POST':
        form = ProductForm(request.POST, business=business)
        if form.is_valid():
            try:
                with transaction.atomic():
                    product = form.save(commit=False)
                    product.business = business
                    product.save()
                    opening_stock = form.cleaned_data.get('initial_stock') or Decimal('0')
                    if opening_stock > 0:
                        opening_cost = form.cleaned_data.get('opening_unit_cost')
                        if opening_cost is None:
                            opening_cost = product.cost_price
                        create_stock_movement(
                            business=business, product=product, direction='IN',
                            movement_type='OPENING', quantity=opening_stock,
                            unit_cost=opening_cost, user=request.user,
                            notes='Opening stock during product registration.'
                        )
                messages.success(request, f'{product.name} has been added successfully.')
                return redirect(
                    'inventory:product_detail',
                    business_id=business.id, product_id=product.id
                )
            except ValidationError as error:
                form.add_error(None, error)
    else:
        form = ProductForm(business=business)
    return render(request, 'inventory/product_form.html', {
        'form': form, 'business': business, 'membership': membership,
        'page_title': 'Add Product',
    })


@login_required
def product_edit(request, business_id, product_id):
    membership = get_business_membership(request, business_id)
    business = membership.business
    product = get_object_or_404(Product, id=product_id, business=business)
    if request.method == 'POST':
        form = ProductForm(request.POST, instance=product, business=business)
        if form.is_valid():
            form.save()
            messages.success(request, 'Product details updated successfully.')
            return redirect(
                'inventory:product_detail',
                business_id=business.id, product_id=product.id
            )
    else:
        form = ProductForm(instance=product, business=business)
    return render(request, 'inventory/product_form.html', {
        'form': form, 'business': business, 'membership': membership,
        'product': product, 'page_title': 'Edit Product',
    })


@login_required
def product_detail(request, business_id, product_id):
    membership = get_business_membership(request, business_id)
    business = membership.business
    product = get_object_or_404(
        Product.objects.select_related('category'),
        id=product_id, business=business
    )
    movements = (
        StockMovement.objects.filter(business=business, product=product)
        .select_related('created_by').order_by('-created_at')
    )
    return render(request, 'inventory/product_detail.html', {
        'business': business, 'membership': membership,
        'product': product, 'movements': movements,
        'batches': product.stock_batches.filter(remaining_quantity__gt=0).order_by('received_at', 'id'),
    })


@login_required
def stock_adjustment(request, business_id, product_id):
    membership = get_business_membership(request, business_id)
    business = membership.business
    product = get_object_or_404(
        Product, id=product_id, business=business, is_active=True
    )
    if not product.track_stock:
        messages.error(request, 'Stock tracking is disabled for this product.')
        return redirect(
            'inventory:product_detail',
            business_id=business.id, product_id=product.id
        )
    if request.method == 'POST':
        form = StockAdjustmentForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    create_stock_movement(
                        business=business, product=product,
                        direction=form.cleaned_data['direction'],
                        movement_type='ADJUSTMENT',
                        quantity=form.cleaned_data['quantity'],
                        unit_cost=(
                            form.cleaned_data.get('unit_cost')
                            if form.cleaned_data.get('unit_cost') is not None
                            else product.cost_price
                        ),
                        user=request.user,
                        notes=form.cleaned_data.get('notes', '')
                    )
                messages.success(request, 'Stock adjustment recorded successfully.')
                return redirect(
                    'inventory:product_detail',
                    business_id=business.id, product_id=product.id
                )
            except ValidationError as error:
                form.add_error(None, error)
    else:
        form = StockAdjustmentForm(initial={'unit_cost': product.cost_price})
    return render(request, 'inventory/stock_adjustment.html', {
        'form': form, 'business': business, 'membership': membership,
        'product': product,
    })


@login_required
def category_list(request, business_id):
    membership = get_business_membership(request, business_id)
    business = membership.business
    categories = (
        ProductCategory.objects.filter(business=business)
        .order_by('name')
    )
    if request.method == 'POST':
        category_id = request.POST.get('category_id')
        category = get_object_or_404(
            ProductCategory, pk=category_id, business=business
        )
        category.is_active = not category.is_active
        category.save(update_fields=['is_active', 'updated_at'])
        state = 'activated' if category.is_active else 'deactivated'
        messages.success(request, f'{category.name} has been {state}.')
        return redirect('inventory:category_list', business_id=business.id)
    return render(request, 'inventory/category_list.html', {
        'business': business, 'membership': membership,
        'categories': categories,
    })


@login_required
def category_create(request, business_id):
    membership = get_business_membership(request, business_id)
    business = membership.business
    if request.method == 'POST':
        form = ProductCategoryForm(request.POST, business=business)
        if form.is_valid():
            category = form.save(commit=False)
            category.business = business
            category.save()
            messages.success(request, f'{category.name} category created.')
            return redirect('inventory:category_list', business_id=business.id)
    else:
        form = ProductCategoryForm(business=business)
    return render(request, 'inventory/category_form.html', {
        'business': business, 'membership': membership,
        'form': form, 'page_title': 'Add category',
    })


@login_required
def category_edit(request, business_id, category_id):
    membership = get_business_membership(request, business_id)
    business = membership.business
    category = get_object_or_404(
        ProductCategory, pk=category_id, business=business
    )
    if request.method == 'POST':
        form = ProductCategoryForm(
            request.POST, instance=category, business=business
        )
        if form.is_valid():
            form.save()
            messages.success(request, 'Category updated successfully.')
            return redirect('inventory:category_list', business_id=business.id)
    else:
        form = ProductCategoryForm(instance=category, business=business)
    return render(request, 'inventory/category_form.html', {
        'business': business, 'membership': membership,
        'form': form, 'category': category, 'page_title': 'Edit category',
    })
