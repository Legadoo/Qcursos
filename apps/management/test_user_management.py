from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, Client
from django.urls import reverse
from apps.security.models import PendingEmail, ActiveLogin

User = get_user_model()


class StudentManagementTests(TestCase):
    def setUp(self):
        self.actor = User.objects.create_user('qc13f-actor@example.invalid', 'NotARealPassword123!', is_staff=True)
        self.student = User.objects.create_user('qc13f-student@example.invalid', 'NotARealPassword123!', first_name='Original')
        self.admin = User.objects.create_user('qc13f-admin@example.invalid', 'NotARealPassword123!', is_staff=True)
        self.superadmin = User.objects.create_superuser('qc13f-super@example.invalid', 'NotARealPassword123!')
        self.client.force_login(self.actor)

    def grant(self, *codes):
        self.actor.user_permissions.add(*Permission.objects.filter(content_type__app_label='accounts', codename__in=codes))

    def data(self, email=None):
        return {'first_name':'Novo','last_name':'Aluno','email':email or self.student.email}

    def test_permission_checks_and_targets(self):
        create = reverse('management:student_create')
        edit = lambda user: reverse('management:student_edit', args=[user.pk])
        self.assertEqual(self.client.get(create).status_code,403)
        self.grant('view_user')
        self.assertEqual(self.client.post(create,self.data('new@example.invalid')).status_code,403)
        self.assertEqual(self.client.post(edit(self.student),self.data()).status_code,403)
        self.grant('add_user','change_user')
        for target in (self.actor,self.admin,self.superadmin):
            self.assertEqual(self.client.get(edit(target)).status_code,403)
            self.assertEqual(self.client.post(edit(target),self.data(target.email)).status_code,403)
        self.student.user_permissions.add(Permission.objects.get(content_type__app_label='accounts',codename='view_user'))
        self.assertEqual(self.client.post(edit(self.student),self.data()).status_code,403)
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(create,self.data('other@example.invalid')).status_code,403)

    def test_create_pending_and_ignore_privilege_fields(self):
        self.grant('view_user','add_user')
        data=self.data('New@Example.invalid') | {'is_staff':'on','is_superuser':'on','is_active':'on','password':'forged'}
        with patch('apps.management.user_management.send_activation') as mail:
            with self.captureOnCommitCallbacks(execute=True):
                response=self.client.post(reverse('management:student_create'),data)
            self.assertEqual(response.status_code,302)
            mail.assert_called_once()
        student=User.objects.get(email='new@example.invalid')
        self.assertFalse(student.is_active or student.is_staff or student.is_superuser or student.has_usable_password())
        self.assertIsNone(PendingEmail.objects.get(user=student).verified_at)
        self.assertEqual(self.client.post(reverse('management:student_create'),data).status_code,200)

    def test_edit_and_email_reverification(self):
        self.grant('view_user','change_user')
        url=reverse('management:student_edit',args=[self.student.pk])
        self.assertEqual(self.client.post(url,self.data()).status_code,302)
        self.student.refresh_from_db()
        self.assertEqual(self.student.first_name,'Novo')
        self.assertTrue(self.student.is_active)
        self.assertEqual(self.client.post(url,self.data('changed@example.invalid')).status_code,200)
        student_client=Client()
        student_client.force_login(self.student)
        self.assertTrue(ActiveLogin.objects.filter(user=self.student).exists())
        with patch('apps.management.user_management.send_activation') as mail:
            with self.captureOnCommitCallbacks(execute=True):
                response=self.client.post(url,self.data('changed@example.invalid') | {'confirm_email_change':'on','is_superuser':'on'})
            self.assertEqual(response.status_code,302)
            mail.assert_called_once()
        self.student.refresh_from_db()
        self.assertEqual(self.student.email,'changed@example.invalid')
        self.assertFalse(self.student.is_active or self.student.is_superuser or self.student.has_usable_password())
        self.assertFalse(ActiveLogin.objects.filter(user=self.student).exists())
        self.assertIsNone(PendingEmail.objects.get(user=self.student).verified_at)

    def test_csrf(self):
        self.grant('view_user','add_user')
        client=Client(enforce_csrf_checks=True)
        client.force_login(self.actor)
        self.assertEqual(client.post(reverse('management:student_create'),self.data('csrf@example.invalid')).status_code,403)
        self.assertFalse(User.objects.filter(email='csrf@example.invalid').exists())
