from .models import BusinessMembership
from .team_permissions import MODULES, membership_has_permission


def team_module_access(request):
    """Expose effective module visibility to workspace and app navigation templates."""
    if not request.user.is_authenticated:
        return {"module_access": {}, "module_rights": {}}

    resolver_match = getattr(request, "resolver_match", None)
    kwargs = getattr(resolver_match, "kwargs", {}) or {}
    business_id = kwargs.get("business_id")

    if not business_id:
        return {"module_access": {}, "module_rights": {}}

    membership = (
        BusinessMembership.objects
        .filter(
            business_id=business_id,
            user=request.user,
            is_active=True,
            business__is_active=True,
        )
        .first()
    )
    if not membership:
        return {"module_access": {}, "module_rights": {}}

    access = {
        module: membership_has_permission(membership, module, "view")
        for module, _label in MODULES
    }
    rights = {
        module: {
            right: membership_has_permission(membership, module, right)
            for right in ("view", "create", "edit", "delete", "process", "view_financials")
        }
        for module, _label in MODULES
    }
    return {
        "module_access": access,
        "module_rights": rights,
        "team_membership": membership,
    }
