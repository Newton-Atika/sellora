
from django.urls import path

from . import views

app_name = 'sales'

urlpatterns = [

    # Sales dashboard
    path(
        '',
        views.sales_dashboard,
        name='dashboard'
    ),

    # Sales transactions
    path(
        'transactions/',
        views.sale_list,
        name='sale_list'
    ),

    path(
        'new/',
        views.sale_create,
        name='sale_create'
    ),

    path(
        'transactions/<int:sale_id>/',
        views.sale_detail,
        name='sale_detail'
    ),

    path(
        'transactions/<int:sale_id>/complete/',
        views.sale_complete,
        name='sale_complete'
    ),

    path(
        'transactions/<int:sale_id>/payment/',
        views.sale_payment,
        name='sale_payment'
    ),

    path(
        'transactions/<int:sale_id>/cancel/',
        views.sale_cancel,
        name='sale_cancel'
    ),

    # Customers
    path(
        'customers/',
        views.customer_list,
        name='customer_list'
    ),

    path(
        'customers/new/',
        views.customer_create,
        name='customer_create'
    ),

    path(
        'customers/<int:customer_id>/',
        views.customer_detail,
        name='customer_detail'
    ),
]
