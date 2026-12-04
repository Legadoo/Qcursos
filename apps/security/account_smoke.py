from uuid import uuid4
from urllib.parse import urlsplit
from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core import mail
from django.db import transaction
from django.test import Client, override_settings
from django.urls import reverse
from .account_views import activation_token, activation_path
from .models import PendingEmail


def run():
    User=get_user_model(); email='verify-'+uuid4().hex+'@example.com'; password='Q!'+uuid4().hex; new='Z!'+uuid4().hex
    def route(name): return reverse('account_security:'+name)
    def link():
        return urlsplit(next(x for x in mail.outbox[-1].body.splitlines() if x.startswith('http'))).path
    with override_settings(ALLOWED_HOSTS=['localhost'],EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',ACCOUNT_BASE_URL='http://127.0.0.1:8000'),transaction.atomic():
        mail.get_connection(); mail.outbox.clear()
        c=Client(HTTP_HOST='localhost',REMOTE_ADDR='192.0.2.50'); other=Client(HTTP_HOST='localhost',REMOTE_ADDR='192.0.2.51')
        assert c.post(reverse('students:signup'),{'email':email,'first_name':'Teste'}).status_code==302
        user=User.objects.get(email=email); assert not user.is_active and not user.has_usable_password() and PendingEmail.objects.filter(user=user).exists()
        assert len(mail.outbox)==1 and 'http://127.0.0.1:8000/' in mail.outbox[-1].body
        first=link()
        assert other.post(reverse('login'),{'username':email,'password':password}).status_code==200
        assert other.get(route('activate')).status_code==200
        assert c.get(first).status_code==302
        user.refresh_from_db(); assert not user.is_active
        csrf=Client(HTTP_HOST='localhost',enforce_csrf_checks=True)
        assert csrf.post(route('activate'),{'new_password1':password,'new_password2':password}).status_code==403
        assert c.post(route('activate'),{'new_password1':password,'new_password2':password}).status_code==302
        user.refresh_from_db(); assert user.is_active and user.check_password(password) and PendingEmail.objects.filter(user=user, verified_at__isnull=False).exists()
        assert other.get(first).status_code==302 and b'Link inv' in other.get(route('activate')).content
        assert c.post(reverse('login'),{'username':email,'password':password}).status_code==302
        print('OK - cadastro inativo, email, ativacao por POST, CSRF, token de uso unico e login.')
        assert other.post(route('reset'),{'email':email}).status_code==302
        reset=link(); assert '/recuperar/' in reset
        response=other.get(reset); assert response.status_code==302 and 'set-password' in response.url
        assert other.post(response.url,{'new_password1':new,'new_password2':new}).status_code==302
        user.refresh_from_db(); assert user.check_password(new) and not user.check_password(password)
        assert c.get(reverse('courses:mine')).status_code==302
        assert other.get(reset).status_code==200
        assert c.post(reverse('login'),{'username':email,'password':new}).status_code==302
        third='W!'+uuid4().hex
        assert c.post(route('change'),{'old_password':new,'new_password1':third,'new_password2':third}).status_code==302
        assert c.get(reverse('courses:mine')).status_code==200
        user.refresh_from_db(); assert user.check_password(third)
        print('OK - recuperacao, sessao antiga invalidada, token consumido e troca autenticada.')
        pending=User.objects.create_user(email='pending-'+uuid4().hex+'@example.com',is_active=False)
        PendingEmail.objects.create(user=pending)
        with patch.object(activation_token,'_now',return_value=activation_token._now()-timedelta(hours=2)):
            expired=activation_path(pending)
        assert other.get(expired).status_code==302 and b'Link inv' in other.get(route('activate')).content
        before=len(mail.outbox)
        for _ in range(3): assert other.post(route('resend'),{'email':pending.email}).status_code==302
        assert len(mail.outbox)==before+3
        assert other.post(route('resend'),{'email':pending.email}).status_code==429
        assert other.post(route('reset'),{'email':'missing-'+uuid4().hex+'@example.com'}).status_code==302
        assert len(mail.outbox)==before+3
        print('OK - expiracao, reenvio limitado e resposta generica para conta inexistente.')
        transaction.set_rollback(True)
    print('OK - registros temporarios revertidos; emails apenas em memoria.')
