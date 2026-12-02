from django.conf import settings
from django.db import models

class ActiveLogin(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='active_login')
    token_digest = models.CharField(max_length=64)
    issued_at = models.DateTimeField()

class AttemptWindow(models.Model):
    key = models.CharField(max_length=64)
    window = models.PositiveBigIntegerField(db_index=True)
    attempts = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['key', 'window'], name='security_attempt_key_window_unique')]
