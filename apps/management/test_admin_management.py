from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from apps.security.account_views import activation_path
from apps.security.models import ActiveLogin, PendingEmail

User=get_user_model()

class AdminDelegationTests(TestCase):
    def setUp(self):
        self.super=User.objects.create_superuser('qc13f3-super@example.invalid','NotARealPassword123!')
        self.actor=User.objects.create_user('qc13f3-actor@example.invalid','NotARealPassword123!',is_staff=True)
        self.student=User.objects.create_user('qc13f3-student@example.invalid','NotARealPassword123!')
        PendingEmail.objects.create(user=self.student,verified_at=timezone.now())
        self.peer=User.objects.create_user('qc13f3-peer@example.invalid','NotARealPassword123!',is_staff=True)
        self.delegate,_=Permission.objects.get_or_create(content_type=ContentType.objects.get_for_model(User),codename='delegate_administrators',defaults={'name':'Delegar administradores QCurso'})
        self.view=Permission.objects.get(content_type__app_label='accounts',codename='view_user')
        self.add=Permission.objects.get(content_type__app_label='accounts',codename='add_user')
        self.change=Permission.objects.get(content_type__app_label='accounts',codename='change_user')
        self.actor.user_permissions.add(self.view,self.add,self.change)
        self.peer.user_permissions.add(self.view,self.add,self.change,self.delegate)
        self.client.force_login(self.actor)
        self.create=reverse('management:admin_create')
    def data(self,email='qc13f3-new@example.invalid',codes=None):
        return {'first_name':'Novo','last_name':'Admin','email':email,'permissions':codes or ['accounts.view_user']}
    def test_denial_and_bounded_creation(self):
        self.assertEqual(self.client.get(self.create).status_code,403)
        self.actor.user_permissions.add(self.delegate)
        for code in ['payments.manage_payments','accounts.delegate_administrators','auth.change_permission','accounts.delete_user']:
            self.assertEqual(self.client.post(self.create,self.data(codes=[code])).status_code,200)
            self.assertFalse(User.objects.filter(email='qc13f3-new@example.invalid').exists())
        with patch('apps.management.admin_management.send_activation') as mail:
            with self.captureOnCommitCallbacks(execute=True):
                response=self.client.post(self.create,self.data()|{'is_superuser':'on','is_active':'on','password':'forged'})
            self.assertEqual(response.status_code,302)
            mail.assert_called_once()
        target=User.objects.get(email='qc13f3-new@example.invalid')
        self.assertTrue(target.is_staff)
        self.assertFalse(target.is_superuser or target.is_active or target.has_usable_password())
        self.assertEqual(set(target.user_permissions.all()),{self.view})
        self.assertIsNone(PendingEmail.objects.get(user=target).verified_at)
        self.assertEqual(self.client.get(reverse('management:admin_permissions',args=[self.peer.pk])).status_code,403)
        self.assertEqual(self.client.post(reverse('management:admin_permissions',args=[self.super.pk]),{'permissions':['accounts.view_user']}).status_code,403)
        self.assertEqual(self.client.post(reverse('management:admin_permissions',args=[self.actor.pk]),{'permissions':['accounts.view_user']}).status_code,403)
    def test_promotion_and_revocation(self):
        self.actor.user_permissions.add(self.delegate)
        student_client=Client(); student_client.force_login(self.student)
        url=reverse('management:admin_promote',args=[self.student.pk])
        self.assertEqual(self.client.post(url,{'permissions':['accounts.view_user'],'is_superuser':'on'}).status_code,302)
        self.student.refresh_from_db()
        self.assertTrue(self.student.is_staff)
        self.assertFalse(self.student.is_superuser)
        self.assertFalse(ActiveLogin.objects.filter(user=self.student).exists())
        self.assertEqual(self.client.post(reverse('management:admin_permissions',args=[self.student.pk]),{'permissions':['accounts.view_user','accounts.change_user']}).status_code,302)
        self.assertEqual(self.client.get(reverse('management:student_edit',args=[self.student.pk])).status_code,403)
    def test_superadmin_and_activation(self):
        self.client.force_login(self.super)
        codes=['accounts.view_user','accounts.add_user','accounts.change_user','accounts.delegate_administrators']
        with patch('apps.management.admin_management.send_activation'):
            self.assertEqual(self.client.post(self.create,self.data(codes=codes)).status_code,302)
        target=User.objects.get(email='qc13f3-new@example.invalid')
        browser=Client()
        self.assertEqual(browser.get(activation_path(target)).status_code,302)
        response=browser.post(reverse('account_security:activate'),{'new_password1':'StrongNewAdmin2026!X','new_password2':'StrongNewAdmin2026!X'})
        self.assertEqual(response.status_code,302)
        target.refresh_from_db()
        self.assertTrue(target.is_active and target.is_staff and target.check_password('StrongNewAdmin2026!X'))
        self.assertFalse(target.is_superuser)
        self.assertTrue(target.has_perm('accounts.delegate_administrators'))
        self.assertIsNotNone(PendingEmail.objects.get(user=target).verified_at)
    def test_unverified_and_csrf(self):
        self.actor.user_permissions.add(self.delegate)
        PendingEmail.objects.filter(user=self.student).update(verified_at=None)
        self.assertEqual(self.client.post(reverse('management:admin_promote',args=[self.student.pk]),{'permissions':['accounts.view_user']}).status_code,403)
        browser=Client(enforce_csrf_checks=True); browser.force_login(self.actor)
        self.assertEqual(browser.post(self.create,self.data()).status_code,403)
        self.assertFalse(User.objects.filter(email='qc13f3-new@example.invalid').exists())
