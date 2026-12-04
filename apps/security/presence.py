"""Approximate presence, not a record of time spent studying."""
from datetime import timedelta
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from .models import ActiveLogin
from .signals import TOKEN, digest

ONLINE_SECONDS = 300
WRITE_SECONDS = 60

def record_presence(request):
    user = request.user
    token = request.session.get(TOKEN)
    if not user.is_authenticated or not user.is_active or not isinstance(token, str):
        return
    now = timezone.now()
    ActiveLogin.objects.filter(user_id=user.pk, token_digest=digest(token)).filter(
        Q(last_seen_at__isnull=True) | Q(last_seen_at__lte=now-timedelta(seconds=WRITE_SECONDS))
    ).update(last_seen_at=now)

@never_cache
@require_POST
@csrf_protect
def heartbeat(request):
    if not request.user.is_authenticated or not request.user.is_active:
        return HttpResponse(status=403)
    record_presence(request)
    return HttpResponse(status=204)

def presence_state(user, last_seen, now):
    if not user.is_active:
        return 'Desativada' if getattr(user, 'blocked', False) else 'Inativa'
    if last_seen is not None and now-timedelta(seconds=ONLINE_SECONDS) <= last_seen <= now:
        return 'Online'
    return 'Offline'
