from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from apps.security.account_views import activation_path
from apps.security.models import ActiveLogin, PendingEmail, AuditEvent
from unittest.mock import patch

User=get_user_model()
PASSWORD='QCurso-Example!2026-Strong'

class StudentControlTests(TestCase):
    def setUp(self):
        self.actor=User.objects.create_user('staff4@example.invalid',PASSWORD,is_staff=True)
        self.student=User.objects.create_user('student4@example.invalid',PASSWORD)
        self.pending=User.objects.create_user('pending4@example.invalid',None,is_active=False)
        PendingEmail.objects.create(user=self.pending)
        self.admin=User.objects.create_user('admin4@example.invalid',PASSWORD,is_staff=True)
        self.superuser=User.objects.create_superuser('super4@example.invalid',PASSWORD)
        self.client.force_login(self.actor)
        self.grant('view_user')
    def grant(self,*codes):
        for code in codes:
            self.actor.user_permissions.add(Permission.objects.get(content_type__app_label='accounts',codename=code))
    def url(self, user, op):
        return reverse('management:student_control',args=[user.pk,op])
    def data(self):
        return {'new_password1':PASSWORD+'new','new_password2':PASSWORD+'new','confirm':'on'}
    def test_permission_and_csrf(self):
        self.assertEqual(self.client.post(self.url(self.student,'senha'),self.data()).status_code,403)
        self.grant('reset_student_password','release_student','toggle_student_active')
        for target in (self.admin,self.superuser,self.actor):
            for op in ('senha','liberar','bloquear','reativar'):
                self.assertEqual(self.client.post(self.url(target,op),self.data()).status_code,403)
        browser=Client(enforce_csrf_checks=True); browser.force_login(self.actor)
        url=self.url(self.student,'bloquear')
        # A new login must invalidate the old browser, not the current one.
        self.assertRedirects(self.client.get(url),reverse('login')+'?sessao=encerrada',fetch_redirect_response=False)
        self.assertEqual(browser.get(url).status_code,200)
        # The current authenticated session must reject a POST without CSRF token.
        self.assertEqual(browser.post(url,{'confirm':'on'}).status_code,403)
        self.assertEqual(browser.get(url).status_code,200)
        self.student.refresh_from_db(); self.assertTrue(self.student.is_active)
    def test_reset_and_session(self):
        self.grant('reset_student_password')
        browser=Client();browser.force_login(self.student)
        self.assertEqual(self.client.post(self.url(self.student,'senha'),{'new_password1':'123','new_password2':'123','confirm':'on'}).status_code,200)
        self.assertEqual(self.client.post(self.url(self.student,'senha'),self.data()).status_code,302)
        self.student.refresh_from_db(); self.assertTrue(self.student.check_password(PASSWORD+'new'))
        self.assertFalse(ActiveLogin.objects.filter(user=self.student).exists())
        self.assertTrue(AuditEvent.objects.filter(target_id=str(self.student.pk),details__operation='admin_student_senha').exists())
    def test_manual_release_not_verified(self):
        self.grant('release_student','toggle_student_active')
        link=activation_path(self.pending)
        self.assertEqual(self.client.post(self.url(self.pending,'liberar'),self.data()).status_code,302)
        self.pending.refresh_from_db(); self.assertTrue(self.pending.is_active)
        state=PendingEmail.objects.get(user=self.pending)
        self.assertIsNone(state.verified_at); self.assertIsNotNone(state.manual_released_at)
        browser=Client(); browser.get(link); browser.post(reverse('account_security:activate'),self.data())
        self.assertIsNone(PendingEmail.objects.get(user=self.pending).verified_at)
        self.client.force_login(self.superuser)
        self.assertEqual(self.client.post(reverse('management:admin_promote',args=[self.pending.pk]),{'permissions':['accounts.view_user']}).status_code,403)
    def test_block_pending_and_reactivate(self):
        self.grant('toggle_student_active','release_student')
        browser=Client(); link=activation_path(self.pending); browser.get(link)
        self.assertEqual(self.client.post(self.url(self.pending,'bloquear'),{'confirm':'on'}).status_code,302)
        browser.post(reverse('account_security:activate'),self.data())
        self.pending.refresh_from_db(); self.assertFalse(self.pending.is_active)
        self.assertEqual(self.client.post(self.url(self.pending,'liberar'),self.data()).status_code,403)
        with patch('apps.management.user_management.send_activation') as mail:
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.client.post(self.url(self.pending,'reativar'),{'confirm':'on'}).status_code,302)
            mail.assert_called_once()
        self.pending.refresh_from_db(); self.assertFalse(self.pending.is_active)
        self.assertIsNone(PendingEmail.objects.get(user=self.pending).admin_blocked_at)
        browser.get(link); browser.post(reverse('account_security:activate'),self.data())
        self.pending.refresh_from_db(); self.assertFalse(self.pending.is_active)
    def test_email_edit_does_not_unblock_legacy(self):
        self.grant('change_user','toggle_student_active')
        self.student.is_active=False; self.student.save(update_fields=['is_active'])
        url=reverse('management:student_edit',args=[self.student.pk])
        with patch('apps.management.user_management.send_activation') as mail:
            with self.captureOnCommitCallbacks(execute=True):
                result=self.client.post(url,{'first_name':'Aluno','last_name':'Teste','email':'changed4@example.invalid','confirm_email_change':'on'})
            self.assertEqual(result.status_code,302); mail.assert_not_called()
        self.student.refresh_from_db(); self.assertFalse(self.student.is_active)
        self.assertFalse(self.student.has_usable_password())
        self.assertIsNotNone(PendingEmail.objects.get(user=self.student).admin_blocked_at)
    def test_block_active(self):
        self.grant('toggle_student_active')
        browser=Client();browser.force_login(self.student)
        self.assertEqual(self.client.post(self.url(self.student,'bloquear'),{'confirm':'on'}).status_code,302)
        self.student.refresh_from_db(); self.assertFalse(self.student.is_active)
        self.assertFalse(ActiveLogin.objects.filter(user=self.student).exists())
        self.assertEqual(self.client.post(self.url(self.student,'reativar'),{'confirm':'on'}).status_code,302)
        self.student.refresh_from_db();self.assertTrue(self.student.is_active)
        self.assertIsNone(PendingEmail.objects.get(user=self.student).verified_at)
