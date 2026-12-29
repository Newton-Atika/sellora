from django.urls import path
from . import views

app_name = 'subscriptions'
urlpatterns = [
    path('business/<int:business_id>/billing/', views.billing, name='billing'),
    path('business/<int:business_id>/pay/', views.start_payment, name='start_payment'),
    path('paystack/callback/', views.payment_callback, name='callback'),
    path('paystack/webhook/', views.paystack_webhook, name='webhook'),
]
