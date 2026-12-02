import uuid
from django.conf import settings
from django.db import models

class Order(models.Model):
    class Status(models.TextChoices):
        OPEN = 'open', 'Aguardando pagamento'
        PAID = 'paid', 'Pago'
        REVERSED = 'reversed', 'Estornado / contestado'
        REVIEW = 'review', 'Revisão necessária'
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    course = models.ForeignKey('courses.Course', on_delete=models.PROTECT)
    title = models.CharField(max_length=180)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    access_days = models.PositiveIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN, db_index=True)
    live = models.BooleanField(default=False)
    collector_id = models.CharField(max_length=40)
    preference_id = models.CharField(max_length=200, blank=True)
    checkout_url = models.URLField(max_length=1000, blank=True)
    applied_payment_id = models.CharField(max_length=40, blank=True)
    enrollment = models.ForeignKey('courses.Enrollment', on_delete=models.PROTECT, null=True, blank=True)
    enrollment_updated_at = models.DateTimeField(null=True, blank=True)
    review_reason = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0,access_days__gt=0), name='payments_order_positive'), models.UniqueConstraint(fields=['user','course','live'],condition=models.Q(status='open'),name='payments_one_open_order')]
        indexes = [models.Index(fields=['user','-created_at'],name='payments_user_date_idx')]
        permissions = [('manage_payments','Consultar e reconciliar pagamentos')]

class Payment(models.Model):
    provider_id = models.CharField(max_length=40, unique=True)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name='transactions')
    status = models.CharField(max_length=40)
    refunded = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    provider_updated_at = models.DateTimeField()
    checked_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ['-checked_at','-pk']
