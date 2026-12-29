from django.urls import path
from . import views

app_name = 'reports'

urlpatterns = [
    path('', views.reports_dashboard, name='overview'),
    path('<str:section>/', views.reports_dashboard, name='section'),
    path('export/summary.csv', views.export_summary_csv, name='export_summary'),
]
