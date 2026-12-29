from django.core.exceptions import PermissionDenied
from .models import BusinessMembership
from .team_permissions import membership_has_permission


class TeamPermissionMiddleware:
    """Enforce module permissions for direct URL access as well as navigation visibility."""

    APP_MODULES = {
        "inventory": "inventory",
        "sales": "sales",
        "purchases": "purchases",
        "expenses": "expenses",
        "manufacturing": "manufacturing",
        "services": "services",
        "reports": "reports",
    }

    VIEW_NAMES = {
        "dashboard", "overview", "section",
        "sale_list", "sale_detail", "customer_list", "customer_detail",
        "product_list", "product_detail", "category_list",
        "purchase_list", "purchase_detail", "supplier_list", "supplier_detail",
        "expense_list", "expense_detail",
        "batch_list", "batch_detail", "recipe_list",
        "service_list", "service_detail", "service_sale_detail",
        "export_summary",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not request.user.is_authenticated or request.user.is_superuser:
            return None

        match = request.resolver_match
        if match is None:
            return None

        namespace = (match.namespace or "").split(":")[0]
        module = self.APP_MODULES.get(namespace)
        if not module:
            return None

        business_id = view_kwargs.get("business_id")
        if not business_id:
            business_id = (match.kwargs or {}).get("business_id")
        if not business_id:
            return None

        membership = BusinessMembership.objects.filter(
            business_id=business_id,
            user=request.user,
            is_active=True,
            business__is_active=True,
        ).first()

        if not membership:
            raise PermissionDenied("You do not have access to this business.")

        # Owners retain full access. Other members must have explicit/effective view access.
        if not membership_has_permission(membership, module, "view"):
            raise PermissionDenied("This app is not included in your business access.")

        name = match.url_name or ""
        if name in self.VIEW_NAMES:
            right = "view"
        elif any(token in name for token in ("create", "new", "add")):
            right = "create"
        elif any(token in name for token in ("edit", "update")):
            right = "edit"
        elif any(token in name for token in ("delete", "void", "cancel", "remove")):
            right = "delete"
        elif any(token in name for token in ("complete", "receive", "payment", "adjust", "process", "toggle")):
            right = "process"
        else:
            right = "view"

        if right != "view" and not membership_has_permission(membership, module, right):
            raise PermissionDenied("You do not have permission to perform this action.")

        return None
