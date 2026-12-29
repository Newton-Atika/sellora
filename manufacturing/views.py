
from decimal import Decimal, ROUND_HALF_UP

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Sum, Count
from django.shortcuts import (
    get_object_or_404,
    redirect,
    render,
)
from django.utils import timezone
from django.views.decorators.http import require_POST

from businesses.models import Business, BusinessMembership

from .models import ProductionRecipe, ProductionBatch
from .forms import (
    ProductionRecipeForm,
    RecipeMaterialFormSet,
    ProductionBatchForm,
    ProductionCompletionForm,
)
from .services import (
    create_production_batch,
    complete_production_batch,
    cancel_production_batch,
)


def get_business(request, business_id):
    business = get_object_or_404(
        Business,
        pk=business_id,
        is_active=True,
    )

    membership = BusinessMembership.objects.filter(
        business=business,
        user=request.user,
        is_active=True,
    ).first()

    if not membership:
        raise PermissionDenied(
            'You do not have access to this business.'
        )

    return business, membership


def get_batch_queryset(business):
    return ProductionBatch.objects.filter(
        business=business
    ).select_related(
        'recipe',
        'recipe__product',
        'created_by',
    ).prefetch_related(
        'materials',
        'materials__product',
    )


@login_required
def manufacturing_dashboard(request, business_id):
    business, membership = get_business(request, business_id)

    recipes = ProductionRecipe.objects.filter(
        business=business,
        is_active=True,
    ).select_related('product').order_by('name')

    batches = get_batch_queryset(business)

    completed_batches = batches.filter(status='COMPLETED')

    total_batches = batches.count()
    completed_count = completed_batches.count()
    draft_count = batches.filter(status='DRAFT').count()

    total_units = completed_batches.aggregate(
        total=Sum('produced_quantity')
    )['total'] or 0

    total_production_cost = completed_batches.aggregate(
        total=Sum('total_production_cost')
    )['total'] or 0

    recent_batches = batches.order_by(
        '-created_at'
    )[:8]

    context = {
        'business': business,
        'membership': membership,
        'recipes': recipes[:6],
        'recent_batches': recent_batches,
        'total_recipes': recipes.count(),
        'total_batches': total_batches,
        'completed_count': completed_count,
        'draft_count': draft_count,
        'total_units': total_units,
        'total_production_cost': total_production_cost,
    }

    return render(
        request,
        'manufacturing/dashboard.html',
        context,
    )


@login_required
def recipe_list(request, business_id):
    business, membership = get_business(request, business_id)

    recipes = ProductionRecipe.objects.filter(
        business=business
    ).select_related(
        'product'
    ).prefetch_related(
        'materials',
        'materials__product',
    ).order_by('-created_at')

    context = {
        'business': business,
        'membership': membership,
        'recipes': recipes,
    }

    return render(
        request,
        'manufacturing/recipe_list.html',
        context,
    )


@login_required
def recipe_create(request, business_id):
    business, membership = get_business(request, business_id)

    if request.method == 'POST':
        form = ProductionRecipeForm(
            request.POST,
            business=business,
        )

        recipe = ProductionRecipe(business=business)

        formset = RecipeMaterialFormSet(
            request.POST,
            instance=recipe,
            form_kwargs={'business': business},
        )

        if form.is_valid() and formset.is_valid():

            output_product = form.cleaned_data['product']

            selected_materials = [
                item.cleaned_data.get('product')
                for item in formset.forms
                if item.cleaned_data
                and not item.cleaned_data.get('DELETE', False)
                and item.cleaned_data.get('product')
            ]

            if output_product in selected_materials:
                form.add_error(
                    'product',
                    'The finished product cannot also be a recipe material.'
                )
            else:
                recipe = form.save(commit=False)
                recipe.business = business
                recipe.created_by = request.user
                recipe.save()

                formset.instance = recipe
                formset.save()

                messages.success(
                    request,
                    'Production recipe created successfully.'
                )

                return redirect(
                    'manufacturing:recipe_list',
                    business_id=business.id,
                )

    else:
        form = ProductionRecipeForm(business=business)

        recipe = ProductionRecipe(business=business)

        formset = RecipeMaterialFormSet(
            instance=recipe,
            form_kwargs={'business': business},
        )

    return render(
        request,
        'manufacturing/recipe_form.html',
        {
            'business': business,
            'membership': membership,
            'form': form,
            'formset': formset,
            'page_title': 'Create Production Recipe',
        },
    )


@login_required
def production_batch_list(request, business_id):
    business, membership = get_business(request, business_id)

    batches = get_batch_queryset(business)

    status = request.GET.get('status', '').strip()

    if status in ['DRAFT', 'COMPLETED', 'CANCELLED']:
        batches = batches.filter(status=status)

    search = request.GET.get('q', '').strip()

    if search:
        batches = batches.filter(
            recipe__name__icontains=search
        ) | batches.filter(
            batch_number__icontains=search
        )

    return render(
        request,
        'manufacturing/batch_list.html',
        {
            'business': business,
            'membership': membership,
            'batches': batches,
            'selected_status': status,
            'search': search,
        },
    )


@login_required
def production_batch_create(request, business_id):
    business, membership = get_business(request, business_id)

    if not ProductionRecipe.objects.filter(
        business=business,
        is_active=True,
    ).exists():
        messages.warning(
            request,
            'Create a production recipe before planning a batch.'
        )

        return redirect(
            'manufacturing:recipe_create',
            business_id=business.id,
        )

    if request.method == 'POST':
        form = ProductionBatchForm(
            request.POST,
            business=business,
        )

        if form.is_valid():
            try:
                batch = create_production_batch(
                    business=business,
                    recipe=form.cleaned_data['recipe'],
                    planned_quantity=form.cleaned_data['planned_quantity'],
                    production_date=form.cleaned_data['production_date'],
                    user=request.user,
                    notes=form.cleaned_data.get('notes', ''),
                )

                messages.success(
                    request,
                    f'Production batch {batch.batch_number} created.'
                )

                return redirect(
                    'manufacturing:batch_detail',
                    business_id=business.id,
                    batch_id=batch.id,
                )

            except ValidationError as exc:
                form.add_error(None, exc)

    else:
        form = ProductionBatchForm(business=business)

    return render(
        request,
        'manufacturing/batch_form.html',
        {
            'business': business,
            'membership': membership,
            'form': form,
            'page_title': 'Plan Production',
        },
    )


@login_required
def production_batch_detail(request, business_id, batch_id):
    business, membership = get_business(request, business_id)

    batch = get_object_or_404(
        get_batch_queryset(business),
        pk=batch_id,
    )

    completion_form = None
    material_rows = []
    estimated_material_cost = Decimal('0.00')

    # A draft batch may have been planned before its raw materials were
    # purchased. Its stored unit_cost is only an old planning snapshot.
    # Show the current catalogue cost for draft estimates instead. When the
    # batch is completed, manufacturing/services.py records the actual FIFO
    # batch-allocation cost on each ProductionBatchMaterial.
    for item in batch.materials.select_related('product').all():
        if batch.status == 'DRAFT':
            display_unit_cost = item.product.cost_price or Decimal('0.00')
            display_quantity = item.planned_quantity
        else:
            display_unit_cost = item.unit_cost or Decimal('0.00')
            display_quantity = item.actual_quantity

        display_total_cost = (display_quantity * display_unit_cost).quantize(
            Decimal('0.01'),
            rounding=ROUND_HALF_UP,
        )

        if batch.status == 'DRAFT':
            estimated_material_cost += display_total_cost

        material_rows.append({
            'item': item,
            'quantity': display_quantity,
            'unit_cost': display_unit_cost,
            'total_cost': display_total_cost,
        })

    if batch.status == 'DRAFT':
        display_material_cost = estimated_material_cost
        display_total_production_cost = (
            estimated_material_cost + (batch.other_cost or Decimal('0.00'))
        ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        display_unit_cost = (
            display_total_production_cost / batch.planned_quantity
        ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        cost_is_estimate = True
        completion_form = ProductionCompletionForm(batch=batch)
    else:
        display_material_cost = batch.total_material_cost
        display_total_production_cost = batch.total_production_cost
        display_unit_cost = batch.unit_cost
        cost_is_estimate = False

    return render(
        request,
        'manufacturing/batch_detail.html',
        {
            'business': business,
            'membership': membership,
            'batch': batch,
            'completion_form': completion_form,
            'material_rows': material_rows,
            'display_material_cost': display_material_cost,
            'display_total_production_cost': display_total_production_cost,
            'display_unit_cost': display_unit_cost,
            'cost_is_estimate': cost_is_estimate,
        },
    )



@login_required
def production_batch_complete(request, business_id, batch_id):
    business, membership = get_business(request, business_id)

    batch = get_object_or_404(
        get_batch_queryset(business),
        pk=batch_id,
    )

    # Only draft batches can be completed.
    if batch.status != 'DRAFT':
        messages.error(
            request,
            'Only draft batches can be completed.'
        )

        return redirect(
            'manufacturing:batch_detail',
            business_id=business.id,
            batch_id=batch.id,
        )

    # GET: Display the production completion form.
    if request.method == 'GET':
        form = ProductionCompletionForm(batch=batch)

        return render(
            request,
            'manufacturing/batch_complete.html',
            {
                'business': business,
                'membership': membership,
                'batch': batch,
                'form': form,
            },
        )

    # Reject unsupported request methods.
    if request.method != 'POST':
        return redirect(
            'manufacturing:batch_detail',
            business_id=business.id,
            batch_id=batch.id,
        )

    # POST: Validate submitted production information.
    form = ProductionCompletionForm(
        request.POST,
        batch=batch,
    )

    if form.is_valid():
        try:
            completed_batch = complete_production_batch(
                batch=batch,
                produced_quantity=form.cleaned_data['produced_quantity'],
                wastage_quantity=form.cleaned_data['wastage_quantity'],
                other_cost=form.cleaned_data['other_cost'],
                materials_used=form.get_materials_used(),
                user=request.user,
            )

            messages.success(
                request,
                f'Production batch {completed_batch.batch_number} completed. '
                'Inventory has been updated.'
            )

            return redirect(
                'manufacturing:batch_detail',
                business_id=business.id,
                batch_id=completed_batch.id,
            )

        except ValidationError as exc:
            form.add_error(None, exc)

    # If validation fails, show the form again with its errors.
    return render(
        request,
        'manufacturing/batch_complete.html',
        {
            'business': business,
            'membership': membership,
            'batch': batch,
            'form': form,
        },
    )



@login_required
@require_POST
def production_batch_cancel(request, business_id, batch_id):
    business, membership = get_business(request, business_id)

    batch = get_object_or_404(
        ProductionBatch,
        pk=batch_id,
        business=business,
    )

    try:
        cancel_production_batch(batch=batch)

        messages.success(
            request,
            'Production batch cancelled.'
        )

    except ValidationError as exc:
        messages.error(request, str(exc))

    return redirect(
        'manufacturing:batch_detail',
        business_id=business.id,
        batch_id=batch.id,
    )
