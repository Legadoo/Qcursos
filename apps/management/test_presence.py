from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, Client, RequestFactory
from django.urls import reverse
from django.utils import timezone
from apps.security.models import ActiveLogin
from apps.security.presence import presence_state
from apps.security.signals import TOKEN, TOUCH, digest, clear_presence
from apps.courses.models import Course, Contest, Enrollment

class PresenceTests(TestCase):
    def setUp(self):
        U=get_user_model()
        self.student=U.objects.create_user(email='presence-student@example.invalid',password='Test-pass-928!')
        self.staff=U.objects.create_user(email='presence-staff@example.invalid',password='Test-pass-928!',is_staff=True)
        self.staff.user_permissions.add(Permission.objects.get(content_type__app_label='accounts',codename='view_user'))
        self.browser=Client();self.browser.force_login(self.student)
        self.admin=Client();self.admin.force_login(self.staff)
    def test_heartbeat_does_not_extend_idle(self):
        self.assertEqual(self.browser.post(reverse('qcurso_presence')).status_code,204)
        s=self.browser.session; old=int(timezone.now().timestamp())-400; s[TOUCH]=old;s.save()
        ActiveLogin.objects.filter(user=self.student).update(last_seen_at=timezone.now()-timedelta(minutes=8))
        self.assertEqual(self.browser.post(reverse('qcurso_presence')).status_code,204)
        self.assertEqual(self.browser.session[TOUCH],old)
        self.assertEqual(presence_state(self.student,ActiveLogin.objects.get(user=self.student).last_seen_at,timezone.now()),'Online')
    def test_anonymous_and_csrf(self):
        self.assertEqual(Client().post(reverse('qcurso_presence')).status_code,403)
        c=Client(enforce_csrf_checks=True);c.force_login(self.student)
        self.assertEqual(c.post(reverse('qcurso_presence')).status_code,403)
        self.assertEqual(c.get(reverse('qcurso_presence')).status_code,405)
    def test_old_logout_cannot_remove_new_session(self):
        token=self.browser.session[TOKEN]; other=Client();other.force_login(self.student)
        r=RequestFactory().post('/sair/');r.session={TOKEN:token}
        clear_presence(None,r,self.student)
        self.assertEqual(ActiveLogin.objects.get(user=self.student).token_digest,digest(other.session[TOKEN]))
        self.assertEqual(self.browser.post(reverse('qcurso_presence')).status_code,302)
        self.assertTrue(ActiveLogin.objects.filter(user=self.student).exists())
        other.post(reverse('logout'))
        self.assertFalse(ActiveLogin.objects.filter(user=self.student).exists())
    def test_details_permissions_and_enrollments(self):
        url=reverse('management:user_details',args=[self.student.pk])
        self.assertEqual(self.browser.get(url).status_code,403)
        c=Contest.objects.create(name='Presenca teste'); course=Course.objects.create(contest=c,role='Teste',edition='1',title='Curso exclusivo teste',price=10,status=Course.Status.PUBLISHED)
        Enrollment.objects.create(user=self.student,course=course,starts_at=timezone.now()-timedelta(days=1),expires_at=timezone.now()+timedelta(days=1))
        response=self.admin.get(url);self.assertEqual(response.status_code,200);self.assertNotContains(response,'Curso exclusivo teste')
        self.staff.user_permissions.add(Permission.objects.get(content_type__app_label='courses',codename='manage_courses'))
        response=self.admin.get(url);self.assertContains(response,'Curso exclusivo teste');self.assertEqual(response.context['active_count'],1)
    def test_offline_and_inactive(self):
        now=timezone.now();self.assertEqual(presence_state(self.student,now-timedelta(minutes=6),now),'Offline')
        self.student.is_active=False;self.assertEqual(presence_state(self.student,now,now),'Inativa')
