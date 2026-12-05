from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from apps.courses.models import Contest, Course, CourseTopic, Enrollment
from apps.library.models import Subject, Topic, Video, Question, PDF
from apps.payments.models import Order
from apps.students.models import TopicProgress
from apps.security.models import AuditEvent

class DraftDeletionTests(TestCase):
    def setUp(self):
        U=get_user_model()
        self.admin=U.objects.create_user(email='delete-admin@example.invalid',password='Test-pass-928!',is_staff=True)
        self.admin.user_permissions.add(*Permission.objects.filter(codename__in=['manage_courses','manage_library']))
        self.student=U.objects.create_user(email='delete-student@example.invalid',password='Test-pass-928!')
        self.client.force_login(self.admin)
        self.contest=Contest.objects.create(name='Concurso teste')
        self.course=Course.objects.create(contest=self.contest,role='Teste',edition='1',title='Curso teste',price=10)
        self.subject=Subject.objects.create(name='Disciplina teste')
        self.topic=Topic.objects.create(subject=self.subject,title='Assunto teste')
    def url(self,kind,obj): return reverse(kind,args=[obj.pk])
    def delete(self,kind,obj): return self.client.post(self.url(kind,obj),{'confirm':'yes'})
    def test_course_delete_only_curriculum(self):
        CourseTopic.objects.create(course=self.course,topic=self.topic)
        url=self.url('courses:course_delete',self.course)
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())
        self.assertEqual(self.client.post(url,{}).status_code,400)
        self.assertEqual(self.delete('courses:course_delete',self.course).status_code,302)
        self.assertFalse(Course.objects.filter(pk=self.course.pk).exists())
        self.assertTrue(Topic.objects.filter(pk=self.topic.pk).exists())
        self.assertTrue(AuditEvent.objects.filter(event='model.deleted',target='courses.course',target_id=str(self.course.pk),actor_id=str(self.admin.pk)).exists())
    def test_published_and_enrollment(self):
        self.course.status=Course.Status.PUBLISHED;self.course.save()
        self.assertEqual(self.delete('courses:course_delete',self.course).status_code,409)
        self.course.status=Course.Status.DRAFT;self.course.save()
        now=timezone.now()
        Enrollment.objects.create(course=self.course,user=self.student,starts_at=now-timedelta(days=2),expires_at=now-timedelta(days=1),revoked_at=now)
        self.assertEqual(self.delete('courses:course_delete',self.course).status_code,409)
    def test_order_blocks(self):
        Order.objects.create(user=self.student,course=self.course,title='Teste',amount=10,access_days=90,collector_id='test')
        self.assertEqual(self.delete('courses:course_delete',self.course).status_code,409)
    def test_contest_subject_empty_only(self):
        self.assertEqual(self.delete('courses:contest_delete',self.contest).status_code,409)
        self.assertEqual(self.delete('library:subject_delete',self.subject).status_code,409)
        self.assertEqual(self.delete('courses:course_delete',self.course).status_code,302)
        self.assertEqual(self.delete('courses:contest_delete',self.contest).status_code,302)
        self.assertEqual(self.delete('library:topic_delete',self.topic).status_code,302)
        self.assertEqual(self.delete('library:subject_delete',self.subject).status_code,302)
    def test_topic_resources(self):
        v=Video.objects.create(topic=self.topic,title='Video',url='https://example.invalid/video')
        q=Question.objects.create(topic=self.topic,statement='Teste?',alternatives=['Sim','Não'],correct_index=0,explanation='Teste.')
        p=PDF.objects.create(topic=self.topic,title='PDF',file='library/test/no-real-file.pdf')
        self.assertEqual(self.delete('library:topic_delete',self.topic).status_code,302)
        for obj in (v,q,p): self.assertFalse(type(obj).objects.filter(pk=obj.pk).exists())
    def test_topic_dependencies_and_history(self):
        child=Topic.objects.create(subject=self.subject,parent=self.topic,title='Filho')
        self.assertEqual(self.delete('library:topic_delete',self.topic).status_code,409)
        child.delete()
        link=CourseTopic.objects.create(course=self.course,topic=self.topic)
        self.assertEqual(self.delete('library:topic_delete',self.topic).status_code,409)
        link.delete()
        now=timezone.now(); enrollment=Enrollment.objects.create(course=self.course,user=self.student,starts_at=now,expires_at=now+timedelta(days=1))
        TopicProgress.objects.create(enrollment=enrollment,topic=self.topic)
        self.assertEqual(self.delete('library:topic_delete',self.topic).status_code,409)
    def test_topic_published(self):
        self.topic.status=Topic.Status.PUBLISHED;self.topic.published_at=timezone.now();self.topic.save()
        self.assertEqual(self.delete('library:topic_delete',self.topic).status_code,409)
    def test_permissions_and_csrf(self):
        routes=[('courses:course_delete',self.course),('courses:contest_delete',self.contest),('library:topic_delete',self.topic),('library:subject_delete',self.subject)]
        c=Client();c.force_login(self.student)
        for name,obj in routes: self.assertEqual(c.post(self.url(name,obj),{'confirm':'yes'}).status_code,403)
        c=Client(enforce_csrf_checks=True);c.force_login(self.admin)
        for name,obj in routes: self.assertEqual(c.post(self.url(name,obj),{'confirm':'yes'}).status_code,403)
        self.admin.user_permissions.clear()
        for name,obj in routes: self.assertEqual(c.get(self.url(name,obj)).status_code,403)
