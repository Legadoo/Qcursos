from django.urls import path
from . import views, user_management, admin_management, student_controls
from apps.security import audit_views

app_name = 'management'
urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('auditoria/', audit_views.audit, name='audit'),
    path('auditoria/buscar/', audit_views.audit_lookup, name='audit_lookup'),
    path('usuarios/', views.users, name='users'),
    path('usuarios/<int:pk>/detalhes/', views.user_details, name='user_details'),
    path('usuarios/novo/', user_management.student_create, name='student_create'),
    path('usuarios/<int:pk>/editar/', user_management.student_edit, name='student_edit'),
    path('usuarios/administrador/novo/', admin_management.admin_create, name='admin_create'),
    path('usuarios/<int:pk>/promover/', admin_management.admin_promote, name='admin_promote'),
    path('usuarios/<int:pk>/permissoes/', admin_management.admin_permissions, name='admin_permissions'),
    path('usuarios/<int:pk>/seguranca/<str:operation>/', student_controls.student_control, name='student_control'),
    path('identidade/', views.appearance, name='appearance'),
    path('marca.png', views.logo, name='logo'),
]
