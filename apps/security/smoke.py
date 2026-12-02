from datetime import timedelta
from uuid import uuid4
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone
from .models import ActiveLogin, AttemptWindow
from .signals import TOUCH, IDLE_SECONDS
from .middleware import WINDOW_SECONDS, permitted, key_for


def run():
    User = get_user_model()
    suffix = uuid4().hex
    email = 'security-'+suffix+'@example.com'
    password = 'T!'+uuid4().hex
    fixed = timezone.now()
    with override_settings(ALLOWED_HOSTS=['localhost']), transaction.atomic():
        user = User.objects.create_user(email=email, password=password)
        a = Client(HTTP_HOST='localhost', REMOTE_ADDR='192.0.2.10')
        b = Client(HTTP_HOST='localhost', REMOTE_ADDR='192.0.2.11')
        login = reverse('login'); mine = reverse('courses:mine')
        assert a.post(login, {'username':email,'password':password}).status_code == 302
        assert a.get(mine).status_code == 200
        assert a.get(mine).headers['Cache-Control'].find('no-store') >= 0
        assert a.get(mine).status_code == 200  # same session, another tab
        assert b.post(login, {'username':email,'password':password}).status_code == 302
        assert b.get(mine).status_code == 200
        response = a.get(mine)
        assert response.status_code == 302 and 'sessao=encerrada' in response.url
        assert b.get(mine).status_code == 200
        assert ActiveLogin.objects.filter(user=user).count() == 1
        print('OK - login real, sessao unica, cache privado e invalidacao anterior.')
        session = b.session
        session[TOUCH] = int(timezone.now().timestamp())-7200
        session.save()
        assert b.get(mine).status_code == 200
        assert b.session[TOUCH] > int(timezone.now().timestamp())-60
        session = b.session
        session[TOUCH] = int(timezone.now().timestamp())-IDLE_SECONDS-1
        session.save()
        response=b.get(mine)
        assert response.status_code == 302 and 'sessao=expirada' in response.url
        print('OK - duas horas sem requisicoes nao encerram sessao; inatividade de 24h encerra.')
        c=Client(HTTP_HOST='localhost', REMOTE_ADDR='192.0.2.12')
        with patch('apps.security.middleware.timezone.now', return_value=fixed):
            for _ in range(8):
                assert c.post(login, {'username':email,'password':'wrong'}).status_code == 200
            blocked=c.post(login, {'username':email,'password':password}, HTTP_X_FORWARDED_FOR='192.0.2.99')
            assert blocked.status_code == 429 and int(blocked['Retry-After']) in range(1,901)
            assert c.post(reverse('admin:login'), {'username':email,'password':'wrong'}).status_code == 429
        with patch('apps.security.middleware.timezone.now', return_value=fixed+timedelta(seconds=WINDOW_SECONDS+1)):
            assert c.post(login, {'username':email,'password':password}).status_code == 302
        assert c.get(mine).status_code == 200
        secure=Client(HTTP_HOST='localhost', REMOTE_ADDR='192.0.2.14', enforce_csrf_checks=True)
        assert secure.post(login, {'username':email,'password':password}).status_code == 403
        assert not secure.session.get('_auth_user_id')
        ip_bucket = [(key_for('login-ip', '192.0.2.40'), 30)]
        for _ in range(30):
            assert permitted(ip_bucket, fixed)
        assert not permitted(ip_bucket, fixed)
        assert permitted(ip_bucket, fixed+timedelta(seconds=WINDOW_SECONDS+1))
        signup_bucket = [(key_for('signup-ip', '192.0.2.41'), 10)]
        for _ in range(10):
            assert permitted(signup_bucket, fixed)
        assert not permitted(signup_bucket, fixed)
        print('OK - limite por IP/conta, admin, cadastro, janela de tempo, cabecalho forjado e CSRF.')
        assert c.post(reverse('logout')).status_code == 302
        assert c.get(mine).status_code == 302
        transaction.set_rollback(True)
    print('OK - registros temporarios revertidos.')
