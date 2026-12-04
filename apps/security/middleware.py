import ipaddress
from datetime import timedelta
from django.contrib.auth import logout
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.utils.crypto import constant_time_compare, salted_hmac
from django.db import transaction
from django.db.models import F
from .models import ActiveLogin, AttemptWindow
from .signals import TOKEN, TOUCH, IDLE_SECONDS, REFRESH_SECONDS, digest
from .presence import record_presence, WRITE_SECONDS

WINDOW_SECONDS = 900


def client_address(request):
    # Never trust arbitrary forwarded headers. Configure trusted proxy separately in production.
    try:
        return str(ipaddress.ip_address(request.META.get('REMOTE_ADDR', '')))
    except ValueError:
        return 'unknown'


def key_for(kind, address, account=''):
    return salted_hmac('qcurso.throttle.v1', f'{kind}|{address}|{account}', algorithm='sha256').hexdigest()


def permitted(buckets, now):
    window = int(now.timestamp()) // WINDOW_SECONDS
    with transaction.atomic():
        # Stable lock order prevents cycles between concurrent requests.
        for key, limit in sorted(buckets):
            row, _ = AttemptWindow.objects.select_for_update().get_or_create(key=key, window=window)
            if row.attempts >= limit:
                return False
            AttemptWindow.objects.filter(pk=row.pk).update(attempts=F('attempts')+1)
    return True


class SecurityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        authenticated = request.user.is_authenticated
        if authenticated:
            token = request.session.get(TOKEN)
            current = ActiveLogin.objects.filter(user_id=request.user.pk).values_list('token_digest', 'last_seen_at').first()
            if not isinstance(token, str) or not current or not constant_time_compare(digest(token), current[0]):
                logout(request)
                response = redirect(reverse('login') + '?sessao=encerrada')
                add_never_cache_headers(response)
                return response
            now = int(timezone.now().timestamp())
            touched = request.session.get(TOUCH, 0)
            if not isinstance(touched, int):
                touched = 0
            if now - touched >= IDLE_SECONDS:
                logout(request)
                response = redirect(reverse('login') + '?sessao=expirada')
                add_never_cache_headers(response)
                return response
            if request.path_info != reverse('qcurso_presence') and now - touched >= REFRESH_SECONDS:
                request.session[TOUCH] = now
                request.session.set_expiry(IDLE_SECONDS)
        response = self.get_response(request)
        if authenticated and request.path_info != reverse('qcurso_presence') and 200 <= response.status_code < 400:
            if current[1] is None or current[1] <= timezone.now()-timedelta(seconds=WRITE_SECONDS):
                record_presence(request)
        if authenticated or request.user.is_authenticated:
            add_never_cache_headers(response)
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        # CSRF middleware runs first. Count submitted attempts, including successes.
        if request.method != 'POST':
            return None
        match = request.resolver_match
        route = match.view_name if match else ''
        if route not in ('login', 'admin:login', 'students:signup', 'account_security:reset', 'account_security:resend', 'account_security:activate', 'account_security:reset_confirm', 'account_security:change'):
            return None
        address = client_address(request)
        if route == 'students:signup':
            buckets = [(key_for('signup-ip', address), 10)]
        elif route in ('account_security:reset', 'account_security:resend'):
            account = str(request.POST.get('email', '')).strip().lower()[:254]
            buckets = [(key_for('mail-ip', address), 10), (key_for('mail-account', '', account), 3)]
        elif route.startswith('account_security:'):
            buckets = [(key_for('account-post-ip', address), 20)]
        else:
            account = str(request.POST.get('username', '')).strip().lower()[:254]
            buckets = [(key_for('login-ip', address), 30), (key_for('login-pair', address, account), 8)]
        now = timezone.now()
        if permitted(buckets, now):
            return None
        response = HttpResponse('Muitas tentativas. Aguarde alguns minutos e tente novamente.', status=429, content_type='text/plain; charset=utf-8')
        response['Retry-After'] = str(WINDOW_SECONDS-int(now.timestamp()) % WINDOW_SECONDS)
        add_never_cache_headers(response)
        return response
