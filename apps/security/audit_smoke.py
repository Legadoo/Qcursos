import logging
from datetime import timedelta
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.courses.models import Course, Contest, Enrollment
from .models import AuditEvent
from .audit import TokenLogFilter


def run():
    User=get_user_model(); suffix=uuid4().hex
    with override_settings(ALLOWED_HOSTS=['localhost'], EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'), transaction.atomic():
        admin=User.objects.create_superuser(email='audit-admin-'+suffix+'@example.invalid',password='Q!'+uuid4().hex)
        staff=User.objects.create_user(email='audit-staff-'+suffix+'@example.invalid',is_staff=True)
        student=User.objects.create_user(email='audit-student-'+suffix+'@example.invalid')
        c=Client(HTTP_HOST='localhost'); c.force_login(admin)
        d=Client(HTTP_HOST='localhost'); d.force_login(student)
        s=Client(HTTP_HOST='localhost'); s.force_login(staff)
        audit=reverse('management:audit')
        assert c.get(audit).status_code==200
        assert d.get(audit).status_code==403 and s.get(audit).status_code==403
        assert c.post(audit).status_code==405
        assert d.get(reverse('payments:finance')).status_code==403
        assert d.get(reverse('library:index')).status_code==403
        assert s.get(reverse('courses:index')).status_code==403
        assert Client(HTTP_HOST='localhost').get(audit).status_code==302
        print('OK - auditoria exclusiva do superusuario e permissoes de gestao.')
        contest=Contest.objects.create(name='Audit '+suffix)
        course=Course.objects.create(contest=contest,role='Agente',edition='Audit',title='Audit',price=10,access_days=90,status=Course.Status.PUBLISHED)
        enroll=reverse('courses:enrollments',args=[course.pk])
        before=AuditEvent.objects.count()
        csrf=Client(HTTP_HOST='localhost',enforce_csrf_checks=True); csrf.force_login(admin)
        assert csrf.post(enroll,{'email':student.email,'days':30}).status_code==403
        assert not Enrollment.objects.filter(user=student,course=course).exists()
        c.force_login(admin)
        assert c.post(enroll,{'email':student.email,'days':30}).status_code==302
        e=Enrollment.objects.get(user=student,course=course)
        row=AuditEvent.objects.filter(event='model.created',target='courses.enrollment',target_id=str(e.pk),actor_id=str(admin.pk)).get()
        assert row.details['student_id']==str(student.pk) and row.details['course_id']==str(course.pk)
        assert AuditEvent.objects.filter(request_id=row.request_id,event='request.admin_post',http_status=302).exists()
        revoke=reverse('courses:revoke',args=[course.pk,e.pk])
        assert c.get(revoke).status_code==405
        assert d.post(revoke).status_code==403
        e.refresh_from_db(); assert e.revoked_at is None
        assert c.post(revoke).status_code==302
        e.refresh_from_db(); assert e.revoked_at is not None
        assert AuditEvent.objects.filter(target='courses.enrollment',target_id=str(e.pk),event='model.saved',details__revoked=True).exists()
        print('OK - CSRF, concessao, revogacao, autoria e correlacao de eventos.')
        assert AuditEvent.objects.filter(event='auth.login',actor_id=str(admin.pk)).exists()
        failed=Client(HTTP_HOST='localhost',REMOTE_ADDR='192.0.2.123')
        assert failed.post(reverse('login'),{'username':student.email,'password':'invalid-'+suffix}).status_code==200
        assert AuditEvent.objects.filter(event='auth.failed',route='login').exists()
        assert AuditEvent.objects.filter(event='request.denied',actor_id=str(student.pk)).exists()
        page=c.get(audit,{'actor':str(admin.pk),'event':'model.created'})
        assert page.status_code==200 and b'courses.enrollment' in page.content
        assert student.email.encode() in page.content and admin.email.encode() in page.content
        assert student.email not in str(row.details)
        lookup=reverse('management:audit_lookup')
        assert d.post(lookup,{'email':student.email}).status_code==403
        assert s.post(lookup,{'email':student.email}).status_code==403
        assert c.get(lookup).status_code==405
        csrf_lookup=Client(HTTP_HOST='localhost',enforce_csrf_checks=True)
        csrf_lookup.force_login(admin)
        assert csrf_lookup.post(lookup,{'email':student.email}).status_code==403
        c.force_login(admin)
        found=c.post(lookup,{'email':student.email.upper()})
        assert found.status_code==302 and student.email not in found['Location']
        assert found['Location'].endswith('?account='+str(student.pk))
        filtered=c.get(found['Location'])
        assert filtered.status_code==200 and student.email.encode() in filtered.content
        assert b'courses.enrollment' in filtered.content
        missing=c.post(lookup,{'email':'missing-'+suffix+'@example.invalid'})
        assert missing.status_code==302 and missing['Location'].endswith('?account=notfound')
        assert b'Nenhum evento registrado' in c.get(missing['Location']).content
        assert student.email.encode() not in c.get(audit,{'account':str(admin.pk),'event':'auth.login'}).content
        record=logging.LogRecord('django.server',20,'',0,'"%s" %s %s',('GET /conta/seguranca/confirmar/UID/SECRET-TOKEN/ HTTP/1.1',302,0),None)
        TokenLogFilter().filter(record)
        assert 'SECRET-TOKEN' not in record.getMessage() and '[redacted]' in record.getMessage()
        assert AuditEvent.objects.count()>before
        print('OK - filtros por email, controle de acesso, dados originais e ocultacao de token no log.')
        transaction.set_rollback(True)
    print('OK - dados de teste revertidos; nenhum email ou pagamento externo.')
