
from django.urls import path

from . import views

app_name = 'services'

urlpatterns = [
    path('', views.service_dashboard, name='dashboard'),

    # Service catalogue
    path('catalogue/', views.service_list, name='service_list'),
    path('catalogue/add/', views.service_create, name='service_create'),
    path(
        'catalogue/<int:service_id>/',
        views.service_detail,
        name='service_detail'
    ),
    path(
        'catalogue/<int:service_id>/edit/',
        views.service_edit,
        name='service_edit'
    ),

    # Service transactions
    path('transactions/', views.service_sale_list, name='sale_list'),
    path(
        'transactions/create/',
        views.service_sale_create,
        name='sale_create'
    ),
    path(
        'transactions/<int:sale_id>/',
        views.service_sale_detail,
        name='service_sale_detail'
    ),
    path(
        'transactions/<int:sale_id>/complete/',
        views.service_sale_complete,
        name='sale_complete'
    ),
    path(
        'transactions/<int:sale_id>/payment/',
        views.service_sale_payment,
        name='sale_payment'
    ),
    path(
        'transactions/<int:sale_id>/cancel/',
        views.service_sale_cancel,
        name='sale_cancel'
    ),
]
