from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
import hashlib, hmac
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.courses.models import Contest, Course, CourseTopic, Enrollment
from apps.library.models import Subject, Topic, Video
from .models import Order, Payment
from . import gateway, service

def run():
    suffix=uuid4().hex
    User=get_user_model()
    with override_settings(ALLOWED_HOSTS=['localhost']), transaction.atomic():
        student=User.objects.create_user(email='pay-'+suffix+'@example.invalid')
        other=User.objects.create_user(email='other-'+suffix+'@example.invalid')
        admin=User.objects.create_superuser(email='admin-'+suffix+'@example.invalid',password=uuid4().hex)
        contest=Contest.objects.create(name='Teste '+suffix)
        course=Course.objects.create(contest=contest,role='Agente',edition='Teste',title='Curso',price=Decimal('97.00'),access_days=90,status='published')
        subject=Subject.objects.create(name='Pagamento '+suffix)
        topic=Topic.objects.create(subject=subject,title='Tema')
        Video.objects.create(topic=topic,title='Vídeo',url='https://example.com/video')
        topic.publish(); CourseTopic.objects.create(course=course,topic=topic)
        config=gateway.Config('fake-token','fake-secret','12345','https://example.invalid',True)
        c=Client(HTTP_HOST='localhost'); c.force_login(student)
        with patch.object(gateway.Config,'load',return_value=config), patch.object(gateway,'preference',return_value=('pref-1','https://www.mercadopago.com.br/checkout/test')) as create:
            checkout=reverse('payments:checkout',args=[course.pk]); assert c.get(checkout).status_code==200
            assert c.post(checkout,{'amount':'0.01'}).status_code==302
            assert c.post(checkout).status_code==302 and create.call_count==1
        order=Order.objects.get(user=student,course=course); assert order.amount==Decimal('97.00')
        assert not Enrollment.objects.filter(user=student,course=course).exists()
        receipt=reverse('payments:receipt',args=[order.reference]); assert c.get(receipt+'?status=approved').status_code==200
        assert not Enrollment.objects.filter(user=student,course=course).exists()
        c.force_login(other); assert c.get(receipt).status_code==404; assert c.get(reverse('payments:finance')).status_code==403
        assert c.get(reverse('payments:history')).status_code==200
        c.force_login(admin); assert c.get(reverse('payments:finance')).status_code==200
        print('OK - preço do servidor, checkout único, retorno não autoriza, isolamento e financeiro.')
        now=timezone.now()
        data=dict(id=1001,external_reference=str(order.reference),transaction_amount='97.00',currency_id='BRL',collector_id=12345,live_mode=True,status='pending',date_last_updated=now.isoformat())
        endpoint=reverse('payments:webhook')+'?data.id=1001&type=payment'
        ts=str(int(now.timestamp())); reqid='teste-request'; digest=hmac.new(config.secret.encode(),f'id:1001;request-id:{reqid};ts:{ts};'.encode(),hashlib.sha256).hexdigest()
        headers={'HTTP_X_SIGNATURE':f'ts={ts},v1={digest}','HTTP_X_REQUEST_ID':reqid}
        with patch.object(gateway.Config,'load',return_value=config),patch.object(gateway,'payment',return_value=data) as remote:
            assert c.post(endpoint).status_code==401 and remote.call_count==0
            assert c.post(endpoint,**headers).status_code==200
        assert not Enrollment.objects.filter(user=student,course=course).exists()
        approved=dict(data,status='approved',date_last_updated=(now+timedelta(seconds=1)).isoformat())
        for invalid in (dict(approved,transaction_amount='1.00'),dict(approved,collector_id=222),dict(approved,live_mode=False),dict(approved,currency_id='USD')):
            try: service.reconcile(config,'1001',invalid)
            except gateway.GatewayError: pass
            else: raise AssertionError('Pagamento incompatível aceito')
        with patch.object(gateway.Config,'load',return_value=config),patch.object(gateway,'payment',return_value=approved):
            assert c.post(endpoint,**headers).status_code==200
            assert c.post(endpoint,**headers).status_code==200
        e=Enrollment.objects.get(user=student,course=course); expires=e.expires_at
        assert e.revoked_at is None and e.expires_at-e.starts_at==timedelta(days=90)
        order.refresh_from_db(); assert order.status=='paid'
        service.reconcile(config,'1001',data)
        e.refresh_from_db(); assert e.expires_at==expires
        c.force_login(student); assert c.get(reverse('courses:study',args=[course.pk])).status_code==200
        assert Payment.objects.filter(order=order).count()==1
        second=dict(approved,id=1002,date_last_updated=(now+timedelta(seconds=2)).isoformat())
        service.reconcile(config,'1002',second); order.refresh_from_db(); assert order.status=='review'
        e.refresh_from_db(); assert e.expires_at==expires
        refunded=dict(approved,status='refunded',transaction_amount_refunded='97.00',date_last_updated=(now+timedelta(seconds=3)).isoformat())
        service.reconcile(config,'1001',refunded); service.reconcile(config,'1001',refunded)
        e.refresh_from_db(); assert e.revoked_at is not None
        assert c.get(reverse('courses:study',args=[course.pk])).status_code==404
        print('OK - assinatura, API, pendência, validação de valor, idempotência, duplicidade e estorno.')
        test=Order.objects.create(user=other,course=course,title=course.title,amount=Decimal('97.00'),access_days=90,collector_id='12345',live=False)
        sandbox=gateway.Config('fake','secret','12345','https://example.invalid',False)
        service.reconcile(sandbox,'1003',dict(approved,id=1003,external_reference=str(test.reference),live_mode=False))
        assert not Enrollment.objects.filter(user=other,course=course).exists()
        print('OK - sandbox nunca libera matrícula real.')
        transaction.set_rollback(True)
    print('OK - testes financeiros revertidos; nenhuma chamada real ou cobrança.')
