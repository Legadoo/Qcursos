from django.conf import settings
from django.db import models

class ActiveLogin(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='active_login')
    token_digest = models.CharField(max_length=64)
    issued_at = models.DateTimeField()
    last_seen_at = models.DateTimeField(null=True, blank=True)

class AttemptWindow(models.Model):
    key = models.CharField(max_length=64)
    window = models.PositiveBigIntegerField(db_index=True)
    attempts = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['key', 'window'], name='security_attempt_key_window_unique')]

class PendingEmail(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='pending_email')
    created_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    manual_released_at = models.DateTimeField(null=True, blank=True)
    admin_blocked_at = models.DateTimeField(null=True, blank=True)

# QCurso - 12C audit events
class AuditEvent(models.Model):
    EVENTS = ('model.created','model.saved','model.deleted','permissions.changed','auth.login','auth.logout','auth.failed','auth.password_changed','request.admin_post','request.denied','request.webhook_accepted','audit.read','questions.imported')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor_id = models.CharField(max_length=64, blank=True, db_index=True)
    event = models.CharField(max_length=48, db_index=True)
    route = models.CharField(max_length=120, blank=True)
    request_id = models.UUIDField(null=True, blank=True, db_index=True)
    target = models.CharField(max_length=80, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [models.Index(fields=['target','target_id','-created_at'], name='security_audit_target_idx')]
