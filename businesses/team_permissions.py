"""Central permission definitions and helpers for Sellora business teams."""
from .models import BusinessModulePermission

MODULES = [
    ('dashboard', 'Dashboard'),
    ('sales', 'Sales & Customers'),
    ('inventory', 'Inventory'),
    ('purchases', 'Purchases & Suppliers'),
    ('expenses', 'Expenses'),
    ('manufacturing', 'Manufacturing'),
    ('services', 'Services'),
    ('reports', 'Reports & Analytics'),
    ('team', 'Team & Access'),
    ('settings', 'Business Settings'),
]
RIGHTS = [
    ('view', 'View'), ('create', 'Create'), ('edit', 'Edit'),
    ('delete', 'Delete'), ('process', 'Complete / Process'),
    ('view_financials', 'View financial details'),
]

# Presets are starting points. Owners can customise every permission afterwards.
ROLE_PRESETS = {
    'admin': {m: set(r for r, _ in RIGHTS) for m, _ in MODULES if m not in {'settings', 'team'}},
    'manager': {
        'dashboard': {'view'}, 'sales': {'view', 'create', 'edit', 'process'},
        'inventory': {'view', 'create', 'edit', 'process'},
        'purchases': {'view', 'create', 'edit', 'process'},
        'expenses': {'view', 'create', 'edit'},
        'manufacturing': {'view', 'create', 'edit', 'process'},
        'services': {'view', 'create', 'edit', 'process'},
        'reports': {'view', 'view_financials'},
    },
    'cashier': {
        'dashboard': {'view'},
        'sales': {'view', 'create', 'process'},
    },
    'inventory': {
        'dashboard': {'view'}, 'inventory': {'view', 'create', 'edit', 'process'},
        'purchases': {'view', 'create'},
    },
    'accountant': {
        'dashboard': {'view'}, 'sales': {'view', 'view_financials'},
        'purchases': {'view', 'view_financials'}, 'expenses': {'view', 'create', 'edit', 'view_financials'},
        'reports': {'view', 'view_financials'},
    },
    'staff': {'dashboard': {'view'}},
    'custom': {},
}


def permissions_for_role(role):
    return ROLE_PRESETS.get(role, ROLE_PRESETS['staff'])


def membership_has_permission(membership, module, right='view'):
    if not membership or not membership.is_active:
        return False
    if membership.role == 'owner':
        return True
    row = membership.module_permissions.filter(module=module).first()
    if row:
        return bool(getattr(row, f'can_{right}', False))
    return right in permissions_for_role(membership.role).get(module, set())


def save_membership_permissions(membership, data):
    for module, _ in MODULES:
        values = {}
        for right, _label in RIGHTS:
            values[f'can_{right}'] = bool(data.get(f'{module}_{right}'))
        BusinessModulePermission.objects.update_or_create(
            membership=membership, module=module, defaults=values
        )
