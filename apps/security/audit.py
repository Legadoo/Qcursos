"""Bounded audit records. Never copy request bodies, URLs, cookies or credentials."""
import logging
import re
from contextvars import ContextVar
from uuid import uuid4
from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db import DatabaseError, transaction
from django.db.models.signals import post_save, post_delete, m2m_changed
from .models import AuditEvent

logger = logging.getLogger(__name__)
current = ContextVar('qcurso_audit_request', default=None)
TRACKED = ('management.Branding', 'library.Subject', 'library.Topic', 'library.Video',
           'library.PDF', 'library.Question', 'courses.Contest', 'courses.Course',
           'courses.CourseTopic', 'courses.Enrollment', 'payments.Order', 'payments.Payment')
PROTECTED = {'management', 'library', 'courses', 'students', 'payments', 'admin'}


def route_of(request):
    match = getattr(request, 'resolver_match', None)
    return (match.view_name or '')[:120] if match else ''


def actor_of(request):
    user = getattr(request, 'user', None)
    return str(user.pk) if user is not None and user.is_authenticated else ''


def record(event, *, request=None, actor=None, target='', target_id='', details=None, http_status=None, using='default'):
    if request is None:
        request = current.get()
    try:
        # A savepoint keeps an audit failure from poisoning an existing business transaction.
        with transaction.atomic(using=using):
            AuditEvent.objects.using(using).create(
                event=event, actor_id=str(actor)[:64] if actor is not None else actor_of(request),
                route=route_of(request), request_id=getattr(request, 'qcurso_audit_id', None),
                target=target[:80], target_id=str(target_id)[:64],
                details=details or {}, http_status=http_status,
            )
    except DatabaseError as exc:
        # Do not log SQL, exceptions containing values, or credentials.
        logger.error('Audit write failed: %s', type(exc).__name__)


def snapshot(instance):
    label = instance._meta.label_lower
    data = {}
    if label == 'courses.enrollment':
        data = {'student_id': str(instance.user_id), 'course_id': str(instance.course_id),
                'revoked': instance.revoked_at is not None,
                'starts_at': instance.starts_at.isoformat(), 'expires_at': instance.expires_at.isoformat()}
    elif label == 'courses.coursetopic':
        data = {'course_id': str(instance.course_id), 'topic_id': str(instance.topic_id)}
    elif label == 'courses.course':
        data = {'status': instance.status if instance.status in ('draft', 'published') else 'other',
                'price': str(instance.price), 'access_days': instance.access_days}
    elif label == 'library.topic':
        data = {'status': instance.status if instance.status in ('draft', 'published') else 'other'}
    elif label == 'payments.order':
        data = {'status': instance.status if instance.status in ('open','paid','review','reversed') else 'other',
                'student_id': str(instance.user_id), 'course_id': str(instance.course_id),
                'amount': str(instance.amount), 'live': instance.live,
                'enrollment_id': str(instance.enrollment_id or '')}
    elif label == 'payments.payment':
        data = {'order_id': str(instance.order_id), 'refunded': str(instance.refunded),
                'status': instance.status if instance.status in ('approved','pending','in_process','rejected','cancelled','refunded','charged_back','in_mediation','authorized') else 'other'}
    elif label == get_user_model()._meta.label_lower:
        data = {'active': instance.is_active, 'staff': instance.is_staff, 'superuser': instance.is_superuser}
    return data


def saved(sender, instance, created, raw=False, using='default', update_fields=None, **kwargs):
    if raw:
        return
    if sender == get_user_model() and update_fields and set(update_fields) == {'last_login'}:
        return
    event = 'model.created' if created else 'model.saved'
    if sender == get_user_model() and not created and (
            (update_fields and 'password' in update_fields) or
            route_of(current.get()) in ('account_security:activate','account_security:reset_confirm','account_security:change')):
        event = 'auth.password_changed'
    record(event, target=sender._meta.label_lower,
           target_id=instance.pk, details=snapshot(instance), using=using)


def deleted(sender, instance, using='default', **kwargs):
    record('model.deleted', target=sender._meta.label_lower, target_id=instance.pk, using=using)


def membership(sender, instance, action, pk_set, using='default', **kwargs):
    if action in ('post_add','post_remove','post_clear'):
        record('permissions.changed', target=instance._meta.label_lower, target_id=instance.pk,
               details={'relation': sender._meta.label_lower, 'operation': action,
                        'count': len(pk_set) if pk_set is not None else None}, using=using)


def logged_in(sender, request, user, **kwargs):
    record('auth.login', request=request, actor=user.pk)


def logged_out(sender, request, user, **kwargs):
    if user is not None:
        record('auth.logout', request=request, actor=user.pk)


def login_failed(sender, credentials, request, **kwargs):
    # Intentionally ignore credentials entirely.
    if request is not None:
        record('auth.failed', request=request)


# Django's development access logs otherwise include one-time tokens in URLs.
TOKEN_PATH = re.compile(r'(/conta/seguranca/(?:confirmar|recuperar)/)[^/\s?"<>]+/[^/\s?"<>]+/')


def redact(value):
    return TOKEN_PATH.sub(r'\1[redacted]/', value) if isinstance(value, str) else value


class TokenLogFilter(logging.Filter):
    def filter(self, entry):
        entry.msg = redact(entry.msg)
        if isinstance(entry.args, tuple):
            entry.args = tuple(redact(x) for x in entry.args)
        elif isinstance(entry.args, dict):
            entry.args = {k: redact(v) for k, v in entry.args.items()}
        return True


def connect():
    User = get_user_model()
    Group = apps.get_model('auth', 'Group')
    for model in [apps.get_model(label) for label in TRACKED] + [User, Group]:
        post_save.connect(saved, sender=model, weak=False, dispatch_uid='qc.audit.save.'+model._meta.label_lower)
        post_delete.connect(deleted, sender=model, weak=False, dispatch_uid='qc.audit.delete.'+model._meta.label_lower)
    for through in (User.groups.through, User.user_permissions.through, Group.permissions.through):
        m2m_changed.connect(membership, sender=through, weak=False, dispatch_uid='qc.audit.m2m.'+through._meta.label_lower)
    user_logged_in.connect(logged_in, weak=False, dispatch_uid='qc.audit.login')
    user_logged_out.connect(logged_out, weak=False, dispatch_uid='qc.audit.logout')
    user_login_failed.connect(login_failed, weak=False, dispatch_uid='qc.audit.failed')
    for name in ('django.server', 'django.request', 'django.security.csrf'):
        log = logging.getLogger(name)
        if not any(isinstance(f, TokenLogFilter) for f in log.filters):
            log.addFilter(TokenLogFilter())


class AuditMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.qcurso_audit_id = uuid4()
        token = current.set(request)
        try:
            response = self.get_response(request)
            match = getattr(request, 'resolver_match', None)
            route = route_of(request)
            actor = actor_of(request)
            staff = actor and request.user.is_staff
            namespace = match.namespace if match else ''
            # An HTTP result is not proof of a successful business operation.
            if staff and request.method == 'POST' and namespace in PROTECTED:
                record('request.admin_post', request=request, http_status=response.status_code)
            elif route == 'payments:webhook' and request.method == 'POST':
                # Avoid unbounded records from invalid public webhooks; existing gateway checks remain.
                if response.status_code == 200:
                    record('request.webhook_accepted', request=request, http_status=200)
            elif actor and response.status_code in (403,404) and namespace in PROTECTED:
                record('request.denied', request=request, http_status=response.status_code)
            elif staff and route == 'management:audit' and response.status_code == 200:
                record('audit.read', request=request, http_status=200)
            return response
        finally:
            current.reset(token)
