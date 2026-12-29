from django.contrib.auth import get_user_model
from django.test import TestCase, RequestFactory
from django.core.exceptions import PermissionDenied
from .models import Business, BusinessMembership, BusinessModulePermission
from .team_permissions import membership_has_permission, permissions_for_role
from .team_middleware import TeamPermissionMiddleware

User = get_user_model()


class TeamPermissionTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='owner@example.com', email='owner@example.com', password='StrongPass123!')
        self.staff = User.objects.create_user(username='staff@example.com', email='staff@example.com', password='StrongPass123!')
        self.business = Business.objects.create(name='Test Shop', created_by=self.owner)
        self.owner_membership = BusinessMembership.objects.create(business=self.business, user=self.owner, role='owner')
        self.staff_membership = BusinessMembership.objects.create(business=self.business, user=self.staff, role='custom')

    def test_owner_has_all_module_permissions(self):
        self.assertTrue(membership_has_permission(self.owner_membership, 'sales', 'delete'))
        self.assertTrue(membership_has_permission(self.owner_membership, 'team', 'edit'))

    def test_custom_member_is_denied_without_permission(self):
        self.assertFalse(membership_has_permission(self.staff_membership, 'sales', 'view'))

    def test_custom_member_can_be_granted_sales_view_only(self):
        BusinessModulePermission.objects.create(membership=self.staff_membership, module='sales', can_view=True)
        self.assertTrue(membership_has_permission(self.staff_membership, 'sales', 'view'))
        self.assertFalse(membership_has_permission(self.staff_membership, 'sales', 'create'))

    def test_suspended_membership_has_no_access(self):
        self.staff_membership.is_active = False
        self.staff_membership.save()
        self.assertFalse(membership_has_permission(self.staff_membership, 'sales', 'view'))

    def test_cashier_preset_is_limited(self):
        preset = permissions_for_role('cashier')
        self.assertIn('create', preset['sales'])
        self.assertNotIn('view_financials', preset['sales'])
        self.assertNotIn('delete', preset['sales'])
