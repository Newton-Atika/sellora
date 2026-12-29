from django.urls import path
from . import views, team_views

app_name = 'businesses'

urlpatterns = [
    path('', views.business_list, name='list'),

    path(
        'create/',
        views.create_business,
        name='create'
    ),

    path(
        '<int:business_id>/',
        views.business_workspace,
        name='workspace'
    ),
    path('<int:business_id>/team/', team_views.team_list, name='team_list'),
    path('<int:business_id>/team/add/', team_views.team_member_create, name='team_member_create'),
    path('<int:business_id>/team/<int:membership_id>/', team_views.team_member_detail, name='team_member_detail'),
    path('<int:business_id>/team/<int:membership_id>/permissions/', team_views.team_member_permissions, name='team_member_permissions'),
    path('<int:business_id>/team/<int:membership_id>/toggle/', team_views.team_member_toggle, name='team_member_toggle'),
    path('<int:business_id>/team/<int:membership_id>/remove/', team_views.team_member_remove, name='team_member_remove'),
    path('<int:business_id>/team/<int:membership_id>/reset-password/', team_views.team_member_reset_password, name='team_member_reset_password'),
]