from django.urls import path
from . import views
app_name='payments'
urlpatterns=[
 path('comprar/<int:pk>/',views.checkout,name='checkout'),
 path('compras/',views.history,name='history'),
 path('compras/<uuid:reference>/',views.receipt,name='receipt'),
 path('pagamentos/webhook/',views.webhook,name='webhook'),
 path('gestao/financeiro/',views.finance,name='finance'),
 path('gestao/financeiro/<uuid:reference>/consultar/',views.refresh,name='refresh'),
]
