from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from .forms import BusinessCreationForm
from .models import Business, BusinessMembership
from .team_permissions import membership_has_permission


@login_required
def business_list(request):
    """
    Display all businesses the current user belongs to.
    """

    memberships = (
        BusinessMembership.objects
        .filter(
            user=request.user,
            is_active=True,
            business__is_active=True
        )
        .select_related('business')
    )

    return render(
        request,
        'businesses/business_list.html',
        {
            'memberships': memberships
        }
    )


@login_required
def create_business(request):
    """
    Create a business and automatically assign the creator as owner.
    """

    if request.method == 'POST':
        form = BusinessCreationForm(request.POST)

        if form.is_valid():

            with transaction.atomic():

                business = form.save(commit=False)
                business.created_by = request.user
                business.save()

                BusinessMembership.objects.create(
                    business=business,
                    user=request.user,
                    role='owner'
                )
                from subscriptions.views import ensure_subscription
                ensure_subscription(business)

            messages.success(
                request,
                f'{business.name} has been created successfully.'
            )

            return redirect(
                'subscriptions:billing',
                business_id=business.id
            )

    else:
        form = BusinessCreationForm()

    return render(
        request,
        'businesses/create_business.html',
        {
            'form': form
        }
    )


@login_required
def business_workspace(request, business_id):
    """
    Display the workspace for a business the user belongs to.
    """

    membership = get_object_or_404(
        BusinessMembership.objects.select_related('business'),
        business_id=business_id,
        user=request.user,
        is_active=True,
        business__is_active=True
    )

    # The workspace is the navigation shell, not a restricted business module.
    # Let active members enter and show only the modules they are allowed to view.
    business = membership.business

    context = {
        'business': business,
        'membership': membership,
    }

    return render(
        request,
        'businesses/workspace.html',
        context
    )