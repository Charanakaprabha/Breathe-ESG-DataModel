from django.urls import path
from . import views

urlpatterns = [
    path('upload/', views.upload_csv, name='upload_csv'),
    path('records/', views.list_records, name='list_records'),
    path('records/<int:pk>/approve/', views.approve_record, name='approve_record'),
    path('records/<int:pk>/reject/', views.reject_record, name='reject_record'),
    path('batches/', views.list_batches, name='list_batches'),
    path('dashboard/stats/', views.dashboard_stats, name='dashboard_stats'),
    path('audit-logs/', views.list_audit_logs, name='list_audit_logs'),
    path('audit-logs/create/', views.create_audit_log, name='create_audit_log'),
    path('audit-logs/clear/', views.clear_audit_logs, name='clear_audit_logs'),
]
