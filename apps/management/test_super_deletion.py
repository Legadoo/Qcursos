from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from apps.courses.models import Contest, Course, CourseTopic, Enrollment
from apps.library.models import Subject, Topic, Video, PDF, Question
from apps.payments.models import Order, Payment
from apps.students.models import TopicProgress, Practice, Answer
from apps.security.models import AuditEvent

class SuperDeletionTests(TestCase):
    password='Test-pass-928!'
    def setUp(self):
        U=get_user_model()
        self.admin=U.objects.create_superuser(email='super-delete@example.invalid',password=self.password)
        self.student=U.objects.create_user(email='student-delete@example.invalid',password=self.password)
        self.staff=U.objects.create_user(email='staff-delete@example.invalid',password=self.password,is_staff=True)
        self.staff.user_permissions.add(*Permission.objects.filter(codename__in=['manage_courses','manage_library']))
        self.client.force_login(self.admin)
        self.contest=Contest.objects.create(name='Concurso teste')
        self.course=Course.objects.create(contest=self.contest,role='Teste',edition='1',title='Curso teste',price=10,status=Course.Status.PUBLISHED)
        self.subject=Subject.objects.create(name='Disciplina teste')
        self.topic=Topic.objects.create(subject=self.subject,title='Assunto teste',status=Topic.Status.PUBLISHED,published_at=timezone.now())
        self.link=CourseTopic.objects.create(course=self.course,topic=self.topic)
        now=timezone.now()
        self.enrollment=Enrollment.objects.create(user=self.student,course=self.course,starts_at=now,expires_at=now+timedelta(days=1))
        self.order=Order.objects.create(user=self.student,course=self.course,title='Teste',amount=10,access_days=90,collector_id='test',enrollment=self.enrollment,status=Order.Status.PAID)
        self.payment=Payment.objects.create(order=self.order,provider_id='test-1',status='approved',provider_updated_at=now)
        self.question=Question.objects.create(topic=self.topic,statement='Teste?',alternatives=['Sim','Não'],correct_index=0,explanation='Teste.')
        self.progress=TopicProgress.objects.create(enrollment=self.enrollment,topic=self.topic)
        self.practice=Practice.objects.create(enrollment=self.enrollment,topic=self.topic)
        self.answer=Answer.objects.create(practice=self.practice,question=self.question,question_key=self.question.pk,statement='Teste?',alternatives=['Sim','Não'],selected_index=0,correct_index=0,explanation='Teste.',is_correct=True)
    def url(self,name,obj): return reverse(name,args=[obj.pk])
    def data(self,url):
        r=self.client.get(url,{'force':'1'});self.assertEqual(r.status_code,200)
        return {'force':'yes','preview':r.context['preview'],'confirmation':'EXCLUIR','password':self.password,'backup':'yes'}
    def gone(self,*objs):
        for obj in objs: self.assertFalse(type(obj).objects.filter(pk=obj.pk).exists(),type(obj).__name__)
    def test_course_history_and_shared_library(self):
        url=self.url('courses:course_delete',self.course)
        data=self.data(url)
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.gone(self.course,self.link,self.enrollment,self.order,self.payment,self.progress,self.practice,self.answer)
        self.assertTrue(Topic.objects.filter(pk=self.topic.pk).exists())
        self.assertTrue(Question.objects.filter(pk=self.question.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.student.pk).exists())
        self.assertTrue(AuditEvent.objects.filter(target='courses.course',target_id=str(self.course.pk),details__operation='superadmin_complete_delete',actor_id=str(self.admin.pk)).exists())
    def test_contest_cascade(self):
        url=self.url('courses:contest_delete',self.contest)
        self.assertEqual(self.client.post(url,self.data(url)).status_code,302)
        self.gone(self.contest,self.course,self.enrollment,self.payment)
        self.assertTrue(Topic.objects.filter(pk=self.topic.pk).exists())
    def test_topic_cascade_and_other_course_preserved(self):
        child=Topic.objects.create(subject=self.subject,parent=self.topic,title='Filho')
        v=Video.objects.create(topic=child,title='Video',url='https://example.invalid/test')
        pdf=PDF.objects.create(topic=child,title='PDF',file='library/test/no-real-file.pdf')
        url=self.url('library:topic_delete',self.topic)
        self.assertEqual(self.client.post(url,self.data(url)).status_code,302)
        self.gone(self.topic,child,v,pdf,self.link,self.question,self.progress,self.practice,self.answer)
        self.course.refresh_from_db();self.assertEqual(self.course.status,Course.Status.DRAFT)
        self.assertTrue(Enrollment.objects.filter(pk=self.enrollment.pk).exists())
        self.assertTrue(Order.objects.filter(pk=self.order.pk).exists())
    def test_subject_cascade(self):
        url=self.url('library:subject_delete',self.subject)
        self.assertEqual(self.client.post(url,self.data(url)).status_code,302)
        self.gone(self.subject,self.topic,self.question,self.link)
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())
    def test_staff_cannot_force(self):
        url=self.url('courses:course_delete',self.course);data=self.data(url)
        c=Client();c.force_login(self.staff)
        self.assertEqual(c.get(url,{'force':'1'}).status_code,403)
        self.assertEqual(c.post(url,data).status_code,403)
        self.assertEqual(c.post(url,{'confirm':'yes'}).status_code,409)
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())
    def test_password_confirmation_and_csrf(self):
        url=self.url('courses:course_delete',self.course);data=self.data(url)
        self.assertEqual(self.client.post(url,{**data,'password':'wrong'}).status_code,403)
        self.assertEqual(self.client.post(url,{**data,'confirmation':'wrong'}).status_code,400)
        c=Client(enforce_csrf_checks=True);c.force_login(self.admin)
        self.assertEqual(c.post(url,data).status_code,403)
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())
    def test_preview_changed(self):
        url=self.url('courses:course_delete',self.course);data=self.data(url)
        user=get_user_model().objects.create_user(email='new-student@example.invalid',password=self.password)
        now=timezone.now(); Enrollment.objects.create(user=user,course=self.course,starts_at=now,expires_at=now+timedelta(days=1))
        self.assertEqual(self.client.post(url,data).status_code,409)
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())
