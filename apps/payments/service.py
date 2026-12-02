from datetime import timedelta
from decimal import Decimal, InvalidOperation
import uuid
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.courses.models import Course, Enrollment
from .models import Order, Payment
from .gateway import GatewayError

@transaction.atomic
def reconcile(config,pid,data):
    # Never trust browser or webhook body status, only authenticated API result.
    try:
        ref=uuid.UUID(str(data['external_reference']))
        amount=Decimal(str(data['transaction_amount']))
        refunded=Decimal(str(data.get('transaction_amount_refunded',0)))
        stamp=parse_datetime(data['date_last_updated'])
        status=str(data['status'])
        if not stamp or timezone.is_naive(stamp) or not amount.is_finite() or not refunded.is_finite() or not 0<=refunded<=amount or len(status)>40: raise ValueError
    except (ValueError,TypeError,KeyError,InvalidOperation,OverflowError) as exc:
        raise GatewayError('Dados de pagamento inválidos.') from exc
    # Lock course first, same order as manual enrollment management.
    candidate=Order.objects.filter(reference=ref).values('pk','course_id').first()
    if not candidate: return None
    course=Course.objects.select_for_update().defer('cover').get(pk=candidate['course_id'])
    order=Order.objects.select_for_update().get(pk=candidate['pk'])
    if (str(data.get('id'))!=str(pid) or data.get('currency_id')!='BRL' or amount!=order.amount or data.get('live_mode') is not order.live or config.live!=order.live or str(data.get('collector_id'))!=order.collector_id or config.collector!=order.collector_id):
        raise GatewayError('Pagamento incompatível com o pedido.')
    p=Payment.objects.filter(provider_id=str(pid)).first()
    if p and p.order_id!=order.pk: raise GatewayError('Pagamento já associado a outro pedido.')
    if p and p.provider_updated_at>stamp: return order
    if p and p.provider_updated_at==stamp:
        if p.status!=status or p.refunded!=refunded: raise GatewayError("Versões conflitantes do pagamento.")
        return order
    if not p: p=Payment(provider_id=str(pid),order=order)
    p.status=status; p.refunded=refunded; p.provider_updated_at=stamp; p.save()
    now=timezone.now()
    def review(reason):
        order.review_reason=reason
        if order.status!=Order.Status.REVERSED: order.status=Order.Status.REVIEW
    if status in ('refunded','charged_back','in_mediation') or refunded>0:
        if order.applied_payment_id==str(pid):
            e=Enrollment.objects.select_for_update().filter(pk=order.enrollment_id).first()
            if e and e.updated_at==order.enrollment_updated_at:
                e.revoked_at=now; e.save(update_fields=['revoked_at','updated_at'])
            else: order.review_reason='Matrícula alterada depois da compra; conferir acesso manualmente.'
            order.status=Order.Status.REVERSED
        elif order.applied_payment_id:
            review('Estorno de pagamento adicional; conferir pedido.')
        elif status!='in_mediation' and order.status==Order.Status.OPEN:
            review('Pagamento revertido antes da liberação; conferir pedido.')
        elif status=='in_mediation': review('Pagamento em contestação.')
    elif status=='approved':
        if order.applied_payment_id:
            if order.applied_payment_id!=str(pid): review('Mais de um pagamento aprovado; não houve segunda liberação.')
        elif order.status==Order.Status.OPEN:
            e=Enrollment.objects.select_for_update().filter(user_id=order.user_id,course=course).first()
            if not order.live:
                # A payment in sandbox must never grant real access.
                order.applied_payment_id=str(pid); order.status=Order.Status.PAID
            elif not order.user.is_active or course.status!=Course.Status.PUBLISHED:
                review('Conta ou preparatório indisponível; conferir manualmente.')
            elif e and e.revoked_at is None and e.expires_at>now:
                review('Já existe matrícula válida ou agendada; conferir manualmente.')
            else:
                if not e: e=Enrollment(user_id=order.user_id,course=course)
                e.starts_at=now; e.expires_at=now+timedelta(days=order.access_days); e.revoked_at=None; e.updated_by=None; e.save()
                order.enrollment=e; order.enrollment_updated_at=e.updated_at
                order.applied_payment_id=str(pid); order.status=Order.Status.PAID
    order.save()
    return order
