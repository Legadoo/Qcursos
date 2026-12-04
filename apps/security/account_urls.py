from django.urls import path
from django.views.generic import TemplateView
from django.views.decorators.cache import never_cache
from . import account_views as v

app_name='account_security'

def page(heading,description):
    return never_cache(TemplateView.as_view(template_name='accounts/security_notice.html',extra_context={'heading':heading,'description':description}))

urlpatterns=[
    path('confirmar/enviado/',page('Confira seu e-mail','Se for possível confirmar a conta, enviaremos um link. Caso já tenha uma conta, entre ou recupere sua senha.'),name='sent'),
    path('confirmar/reenviar/',v.resend,name='resend'),
    path('confirmar/concluido/',page('Conta ativada','Seu e-mail foi confirmado. Entre com a senha que você definiu.'),name='activated'),
    path('confirmar/<str:uidb64>/<str:token>/',v.activate_link,name='activate_link'),
    path('confirmar/',v.activate,name='activate'),
    path('recuperar/',v.ResetRequest.as_view(),name='reset'),
    path('recuperar/enviado/',page('Confira seu e-mail','Se houver uma conta apta a recuperar a senha, enviaremos um link.'),name='reset_sent'),
    path('recuperar/concluido/',page('Senha redefinida','Entre novamente utilizando sua nova senha.'),name='reset_complete'),
    path('recuperar/<str:uidb64>/<str:token>/',v.ResetConfirm.as_view(),name='reset_confirm'),
    path('alterar-senha/',v.ChangePassword.as_view(),name='change'),
    path('alterar-senha/concluido/',page('Senha alterada','Sua nova senha foi salva.'),name='changed'),
]
