
from django.urls import path

from . import views

app_name = 'expenses'

urlpatterns = [
    path('', views.expenses_dashboard, name='dashboard'),

    path('transactions/', views.expense_list, name='expense_list'),
    path('new/', views.expense_create, name='expense_create'),

    path(
        'transactions/<int:expense_id>/',
        views.expense_detail,
        name='expense_detail'
    ),

    path(
        'transactions/<int:expense_id>/payment/',
        views.expense_payment,
        name='expense_payment'
    ),

    path(
        'transactions/<int:expense_id>/void/',
        views.expense_void,
        name='expense_void'
    ),

    path('categories/', views.category_list, name='category_list'),
    path(
        'categories/new/',
        views.category_create,
        name='category_create'
    ),
]
