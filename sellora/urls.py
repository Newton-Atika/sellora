from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path("admin/", admin.site.urls),
    path('business/<int:business_id>/services/',include('services.urls')),
    path('subscriptions/', include('subscriptions.urls')),
    path('business/<int:business_id>/reports/', include('reports.urls')),
    path('business/<int:business_id>/manufacturing/',include('manufacturing.urls')),
    path('business/<int:business_id>/expenses/',include('expenses.urls')),
    path('business/<int:business_id>/sales/',include('sales.urls')),
    path('purchases/',include('purchases.urls')),
    path('inventory/', include('inventory.urls')),
    path('businesses/', include('businesses.urls')),
    path('accounts/', include('accounts.urls')),
    path("", include("home.urls")),
]
# Sellora subscription payments (set these in the deployment environment).
import os
PAYSTACK_SECRET_KEY = os.environ.get('PAYSTACK_SECRET_KEY', '')
PAYSTACK_PUBLIC_KEY = os.environ.get('PAYSTACK_PUBLIC_KEY', '')
TIME_ZONE = 'Africa/Nairobi'
EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'billing@ sellora.space'.replace(' ', ''))
