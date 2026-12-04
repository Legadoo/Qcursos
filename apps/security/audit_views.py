from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST
from urllib.parse import urlencode
from apps.management.views import staff_only
from .models import AuditEvent


def account_id(value):
    value = str(value or '')
    if value.isascii() and value.isdigit() and len(value) <= 19:
        number = int(value)
        if 0 < number <= 9223372036854775807:
            return str(number)
    return ''


@staff_only
@require_POST
@csrf_protect
@never_cache
def audit_lookup(request):
    if not request.user.is_superuser:
        raise PermissionDenied
    email = request.POST.get('email', '').strip()
    ids = []
    if email and len(email) <= 254:
        ids = list(get_user_model().objects.filter(email__iexact=email).values_list('pk', flat=True)[:2])
    # Never place the submitted email in the URL or request access logs.
    account = str(ids[0]) if len(ids) == 1 else 'notfound'
    return redirect(reverse('management:audit') + '?' + urlencode({'account': account}))


@staff_only
@require_GET
@never_cache
def audit(request):
    if not request.user.is_superuser:
        raise PermissionDenied
    User = get_user_model()
    user_label = User._meta.label_lower
    qs = AuditEvent.objects.all()
    event = request.GET.get('event', '')[:48]
    actor = request.GET.get('actor', '')[:64]
    raw_account = request.GET.get('account', '')[:64]
    account = account_id(raw_account)
    if raw_account == 'notfound':
        account = 'notfound'
    if event in AuditEvent.EVENTS:
        qs = qs.filter(event=event)
    else:
        event = ''
    if actor and actor.isascii() and actor.isdigit():
        qs = qs.filter(actor_id=actor)
    else:
        actor = ''
    if account == 'notfound':
        qs = qs.none()
    elif account:
        qs = qs.filter(Q(actor_id=account) | Q(details__student_id=account) |
                       Q(target=user_label, target_id=account))
    page = Paginator(qs, 25).get_page(request.GET.get('page'))
    rows = list(page.object_list)
    ids = {account} if account and account != 'notfound' else set()
    for row in rows:
        row.actor_lookup_id = account_id(row.actor_id)
        details = row.details if isinstance(row.details, dict) else {}
        row.student_lookup_id = account_id(details.get('student_id'))
        if not row.student_lookup_id and row.target == user_label:
            row.student_lookup_id = account_id(row.target_id)
        ids.update(x for x in (row.actor_lookup_id, row.student_lookup_id) if x)
    # One batched lookup, not one query per audit event.
    emails = {str(pk): email for pk, email in User.objects.filter(pk__in=ids).values_list('pk', 'email')}
    for row in rows:
        row.actor_email = emails.get(row.actor_lookup_id, '')
        row.student_email = emails.get(row.student_lookup_id, '')
    page.object_list = rows
    return render(request, 'management/audit.html', {
        'page_obj': page, 'event': event, 'actor': actor,
        'account': account, 'account_email': emails.get(account, ''),
        'events': AuditEvent.EVENTS,
    })
