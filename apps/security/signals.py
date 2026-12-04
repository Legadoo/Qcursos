import secrets
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from .models import ActiveLogin

TOKEN = 'qcurso_active_login_v1'
TOUCH = 'qcurso_session_touch_v1'
IDLE_SECONDS = 86400
REFRESH_SECONDS = 300


def digest(token):
    return salted_hmac('qcurso.active.login.v1', token, algorithm='sha256').hexdigest()


@receiver(user_logged_in, dispatch_uid='qcurso.security.single_login.v1')
def register_login(sender, request, user, **kwargs):
    if request is None or not hasattr(request, 'session'):
        return
    token = secrets.token_urlsafe(32)
    now = timezone.now()
    # Serialize competing logins, including the first login for an account.
    with transaction.atomic():
        sender._default_manager.select_for_update().get(pk=user.pk)
        ActiveLogin.objects.update_or_create(user_id=user.pk, defaults={
            'token_digest': digest(token), 'issued_at': now, 'last_seen_at': now,
        })
    request.session[TOKEN] = token
    request.session[TOUCH] = int(now.timestamp())
    request.session.set_expiry(IDLE_SECONDS)


@receiver(user_logged_out, dispatch_uid='qcurso.security.presence_logout.v1')
def clear_presence(sender, request, user, **kwargs):
    if user is None or request is None or not hasattr(request, 'session'):
        return
    token = request.session.get(TOKEN)
    if isinstance(token, str):
        # Never remove a newer login when an old browser is logged out.
        ActiveLogin.objects.filter(user_id=user.pk, token_digest=digest(token)).delete()
