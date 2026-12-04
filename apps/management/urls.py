from django.urls import path
from . import views
from apps.security import audit_views

app_name = 'management'
urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('auditoria/', audit_views.audit, name='audit'),
    path('auditoria/buscar/', audit_views.audit_lookup, name='audit_lookup'),
    path('usuarios/', views.users, name='users'),
    path('identidade/', views.appearance, name='appearance'),
    path('marca.png', views.logo, name='logo'),
]
