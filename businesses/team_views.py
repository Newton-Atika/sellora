from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import Business, BusinessMembership, TeamActivityLog
from .team_forms import TeamMemberCreateForm, TeamPermissionsForm, OwnerPasswordResetForm
from .team_permissions import MODULES, RIGHTS, permissions_for_role, save_membership_permissions

User = get_user_model()


def _owner_membership(request, business_id):
    membership = get_object_or_404(
        BusinessMembership.objects.select_related('business'),
        business_id=business_id, user=request.user,
        is_active=True, business__is_active=True
    )
    if membership.role != 'owner':
        raise PermissionDenied('Only the business owner can manage team accounts and access.')
    return membership


def _log(business, actor, target, action, description=''):
    TeamActivityLog.objects.create(
        business=business, actor=actor, target_user=target,
        action=action, description=description[:255]
    )


@login_required
def team_list(request, business_id):
    owner_membership = _owner_membership(request, business_id)
    members = BusinessMembership.objects.filter(
        business=owner_membership.business
    ).select_related('user').prefetch_related('module_permissions')
    active_count = members.filter(is_active=True).count()
    inactive_count = members.filter(is_active=False).count()
    return render(request, 'businesses/team_list.html', {
        'business': owner_membership.business,
        'owner_membership': owner_membership,
        'members': members,
        'active_count': active_count,
        'inactive_count': inactive_count,
        'total_count': members.count(),
        'activity': TeamActivityLog.objects.filter(business=owner_membership.business).select_related('actor', 'target_user')[:8],
    })


@login_required
def team_member_create(request, business_id):
    owner_membership = _owner_membership(request, business_id)
    business = owner_membership.business
    if request.method == 'POST':
        form = TeamMemberCreateForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email']
            with transaction.atomic():
                user = User.objects.filter(email__iexact=email).first()
                is_new = user is None
                if is_new:
                    user = User.objects.create_user(
                        username=email, email=email,
                        first_name=form.cleaned_data['first_name'].strip(),
                        last_name=form.cleaned_data['last_name'].strip(),
                        password=form.cleaned_data['password']
                    )
                elif BusinessMembership.objects.filter(business=business, user=user).exists():
                    form.add_error('email', 'This person is already a member of this business.')
                    return render(request, 'businesses/team_member_form.html', {'business': business, 'form': form})

                membership = BusinessMembership.objects.create(
                    business=business, user=user, role=form.cleaned_data['role'], is_active=True
                )
                preset = permissions_for_role(membership.role)
                permission_data = {}
                for module, _ in MODULES:
                    for right, _label in RIGHTS:
                        permission_data[f'{module}_{right}'] = right in preset.get(module, set())
                save_membership_permissions(membership, permission_data)
                _log(business, request.user, user, 'created', f'{"Created new Sellora account and added" if is_new else "Added existing Sellora account to"} {business.name}. Role: {membership.get_role_display()}.')
            messages.success(request, f'{user.get_full_name() or user.email} has been added to your team.')
            if is_new:
                messages.info(request, 'The initial password was saved securely. Share it privately with the team member. Sellora does not display stored passwords later; you can reset it from this page.')
            return redirect('businesses:team_member_detail', business_id=business.id, membership_id=membership.id)
    else:
        form = TeamMemberCreateForm()
    return render(request, 'businesses/team_member_form.html', {'business': business, 'form': form})


@login_required
def team_member_detail(request, business_id, membership_id):
    owner_membership = _owner_membership(request, business_id)
    member = get_object_or_404(
        BusinessMembership.objects.select_related('user').prefetch_related('module_permissions'),
        id=membership_id, business=owner_membership.business
    )
    if member.role == 'owner' and member.user_id != request.user.id:
        raise PermissionDenied('Owner access cannot be managed from the team page.')
    form = TeamPermissionsForm(membership=member)
    existing = {p.module: p for p in member.module_permissions.all()}
    permission_rows = []
    for module, label in MODULES:
        row = existing.get(module)
        preset_rights = permissions_for_role(member.role).get(module, set())
        checks = [
            {
                'key': f'{module}_{right}',
                'checked': bool(getattr(row, f'can_{right}', False)) if row else right in preset_rights
            }
            for right, _ in RIGHTS
        ]
        permission_rows.append({'label': label, 'checks': checks})
    return render(request, 'businesses/team_member_detail.html', {
        'business': owner_membership.business, 'member': member,
        'form': form, 'modules': MODULES, 'rights': RIGHTS,
        'permission_rows': permission_rows,
    })


@login_required
@require_POST
def team_member_permissions(request, business_id, membership_id):
    owner_membership = _owner_membership(request, business_id)
    member = get_object_or_404(BusinessMembership, id=membership_id, business=owner_membership.business)
    if member.role == 'owner':
        raise PermissionDenied('Owner permissions cannot be changed.')
    form = TeamPermissionsForm(request.POST, membership=member)
    if form.is_valid():
        with transaction.atomic():
            save_membership_permissions(member, form.cleaned_data)
            _log(owner_membership.business, request.user, member.user, 'permissions', 'Updated module permissions.')
        messages.success(request, 'Team member permissions have been updated.')
    return redirect('businesses:team_member_detail', business_id=business_id, membership_id=membership_id)


@login_required
@require_POST
def team_member_toggle(request, business_id, membership_id):
    owner_membership = _owner_membership(request, business_id)
    member = get_object_or_404(BusinessMembership, id=membership_id, business=owner_membership.business)
    if member.role == 'owner' or member.user_id == request.user.id:
        raise PermissionDenied('You cannot suspend the business owner.')
    member.is_active = not member.is_active
    member.save(update_fields=['is_active'])
    action = 'activated' if member.is_active else 'suspended'
    _log(owner_membership.business, request.user, member.user, action, 'Business membership access changed.')
    messages.success(request, f'{member.user.get_full_name() or member.user.email} access has been {action}.')
    return redirect('businesses:team_list', business_id=business_id)


@login_required
@require_POST
def team_member_remove(request, business_id, membership_id):
    owner_membership = _owner_membership(request, business_id)
    member = get_object_or_404(BusinessMembership, id=membership_id, business=owner_membership.business)
    if member.role == 'owner' or member.user_id == request.user.id:
        raise PermissionDenied('The business owner cannot be removed from their own business.')
    target = member.user
    _log(owner_membership.business, request.user, target, 'removed', 'Membership removed from business.')
    member.delete()  # The Sellora user account is intentionally retained.
    messages.success(request, 'The member was removed from this business. Their Sellora account was not deleted.')
    return redirect('businesses:team_list', business_id=business_id)


@login_required
def team_member_reset_password(request, business_id, membership_id):
    owner_membership = _owner_membership(request, business_id)
    member = get_object_or_404(BusinessMembership.objects.select_related('user'), id=membership_id, business=owner_membership.business)
    if member.role == 'owner':
        raise PermissionDenied('The owner password cannot be reset from team management.')
    if request.method == 'POST':
        form = OwnerPasswordResetForm(request.POST, user=member.user)
        if form.is_valid():
            member.user.set_password(form.cleaned_data['password'])
            member.user.save(update_fields=['password'])
            _log(owner_membership.business, request.user, member.user, 'password_reset', 'Owner reset the account password.')
            messages.success(request, 'Password reset successfully. Share the new password privately with the team member.')
            return redirect('businesses:team_member_detail', business_id=business_id, membership_id=membership_id)
    else:
        form = OwnerPasswordResetForm(user=member.user)
    return render(request, 'businesses/team_password_reset.html', {'business': owner_membership.business, 'member': member, 'form': form})
