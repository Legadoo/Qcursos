from django.urls import path
from . import views

app_name = 'management'
urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('usuarios/', views.users, name='users'),
    path('identidade/', views.appearance, name='appearance'),
    path('marca.png', views.logo, name='logo'),
]
