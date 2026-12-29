
from django.urls import path

from . import views

app_name = 'purchases'

urlpatterns = [
    path(
        '<int:business_id>/',
        views.purchase_dashboard,
        name='dashboard'
    ),

    path(
        '<int:business_id>/suppliers/',
        views.supplier_list,
        name='supplier_list'
    ),

    path(
        '<int:business_id>/suppliers/add/',
        views.supplier_create,
        name='supplier_create'
    ),

    path(
        '<int:business_id>/suppliers/<int:supplier_id>/',
        views.supplier_detail,
        name='supplier_detail'
    ),

    path(
        '<int:business_id>/list/',
        views.purchase_list,
        name='purchase_list'
    ),

    path(
        '<int:business_id>/create/',
        views.purchase_create,
        name='purchase_create'
    ),

    path(
        '<int:business_id>/<int:purchase_id>/',
        views.purchase_detail,
        name='purchase_detail'
    ),

    path(
        '<int:business_id>/<int:purchase_id>/receive/',
        views.receive_purchase_view,
        name='receive_purchase'
    ),

    path(
        '<int:business_id>/<int:purchase_id>/payment/',
        views.supplier_payment,
        name='supplier_payment'
    ),
]
