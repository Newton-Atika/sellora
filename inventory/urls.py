from django.urls import path
from . import views

app_name = 'inventory'

urlpatterns = [
    path('<int:business_id>/', views.inventory_dashboard, name='dashboard'),
    path('<int:business_id>/products/', views.product_list, name='product_list'),
    path('<int:business_id>/products/create/', views.product_create, name='product_create'),
    path('<int:business_id>/products/<int:product_id>/', views.product_detail, name='product_detail'),
    path('<int:business_id>/products/<int:product_id>/edit/', views.product_edit, name='product_edit'),
    path('<int:business_id>/products/<int:product_id>/adjust-stock/', views.stock_adjustment, name='stock_adjustment'),
    path('<int:business_id>/categories/', views.category_list, name='category_list'),
    path('<int:business_id>/categories/create/', views.category_create, name='category_create'),
    path('<int:business_id>/categories/<int:category_id>/edit/', views.category_edit, name='category_edit'),
]
