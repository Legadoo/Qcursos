from datetime import timedelta
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.library.models import Subject,Topic,Question,Video
from apps.courses.models import Contest,Course,CourseTopic,Enrollment
from .models import Practice,Answer,TopicProgress
from .views import signature


def run():
    suffix=uuid4().hex; User=get_user_model()
    def u(name,*args): return reverse('students:'+name,args=args)
    def c(name,*args): return reverse('courses:'+name,args=args)
    with override_settings(ALLOWED_HOSTS=['localhost'], EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'),transaction.atomic():
        client=Client(HTTP_HOST='localhost'); stranger=Client(HTTP_HOST='localhost')
        assert client.get(u('signup')).status_code==200
        email=f'student-{suffix}@example.com'; password='Q!'+uuid4().hex
        assert client.post(u('signup'),dict(first_name='Estudante',email=email,password1=password,password2=password)).status_code==302
        student=User.objects.get(email=email); assert not student.is_active and not student.has_usable_password()
        from apps.security.account_views import activation_path
        assert client.get(activation_path(student)).status_code==302
        assert client.post(reverse('account_security:activate'), {'new_password1':password,'new_password2':password}).status_code==302
        student.refresh_from_db(); assert student.is_active and student.check_password(password) and not student.is_staff and not student.is_superuser
        other=User.objects.create_user(email=f'other-{suffix}@example.com')
        contest=Contest.objects.create(name='Teste '+suffix)
        course=Course.objects.create(contest=contest,role='A',edition='1',title='Curso '+suffix,price=1,status='published')
        second=Course.objects.create(contest=contest,role='B',edition='1',title='Outro '+suffix,price=1,status='published')
        subject=Subject.objects.create(name='Teste '+suffix)
        topic=Topic.objects.create(subject=subject,title='Assunto '+suffix)
        hidden=Topic.objects.create(subject=subject,title='Outro assunto '+suffix)
        q1=Question.objects.create(topic=topic,statement='Primeira '+suffix,alternatives=['Um','Dois'],correct_index=1,explanation='SEGREDO_'+suffix,position=10)
        q2=Question.objects.create(topic=topic,statement='Segunda '+suffix,alternatives=['Três','Quatro'],correct_index=0,explanation='OUTRO_SEGREDO_'+suffix,position=20)
        Video.objects.create(topic=hidden,title='Video',url='https://example.com/video'); topic.publish(); hidden.publish()
        CourseTopic.objects.create(course=course,topic=topic); CourseTopic.objects.create(course=second,topic=topic); CourseTopic.objects.create(course=second,topic=hidden)
        now=timezone.now(); e=Enrollment.objects.create(user=student,course=course,starts_at=now,expires_at=now+timedelta(days=30))
        e2=Enrollment.objects.create(user=student,course=second,starts_at=now,expires_at=now+timedelta(days=30))
        other_e=Enrollment.objects.create(user=other,course=course,starts_at=now,expires_at=now+timedelta(days=30))
        pk,tid=course.pk,topic.pk
        assert client.get(c('mine')).status_code==302
        client.force_login(student); stranger.force_login(other)
        assert client.get(c('mine')).status_code==200
        assert client.get(c('topic',pk,hidden.pk)).status_code==404
        assert client.get(c('topic',pk,tid)).status_code==200
        assert client.post(u('complete',pk,tid),{'action':'complete'}).status_code==302
        assert TopicProgress.objects.get(enrollment=e,topic=topic).completed
        assert not TopicProgress.objects.filter(enrollment=e2,topic=topic,completed=True).exists()
        assert client.get(c('mine')).status_code==200
        assert client.get(c('study',pk)).status_code==200
        assert client.get(u('question_hub')).status_code==200
        assert client.get(u('start',pk,tid)).status_code==405
        assert client.post(u('start',pk,tid)).status_code==302
        p=Practice.objects.get(enrollment=e,topic=topic)
        assert client.post(u('start',pk,tid)).status_code==302 and Practice.objects.filter(enrollment=e,topic=topic).count()==1
        args=(pk,tid,p.pk)
        r=client.get(u('practice',*args)); assert r.status_code==200 and q1.statement.encode() in r.content and q1.explanation.encode() not in r.content and q2.statement.encode() not in r.content
        assert stranger.get(u('practice',*args)).status_code==404
        assert client.get(u('practice',second.pk,tid,p.pk)).status_code==404
        assert client.post(u('answer',*args),dict(question_id=q2.pk,signature=signature(q2),choice='0')).status_code==400
        assert client.post(u('answer',*args),dict(question_id=q1.pk,signature='invalid',choice='0')).status_code==400
        assert client.post(u('answer',*args),dict(question_id=q1.pk,signature=signature(q1),choice='9')).status_code==400
        payload=dict(question_id=q1.pk,signature=signature(q1),choice='0')
        assert client.post(u('answer',*args),payload).status_code==302
        a=p.answers.get(); assert not a.is_correct
        r=client.get(u('result',*args,a.pk)); assert r.status_code==200 and q1.explanation.encode() in r.content
        assert stranger.get(u('result',*args,a.pk)).status_code==404
        assert client.post(u('answer',*args),payload).status_code==302 and p.answers.count()==1
        assert client.get(u('practice',*args)).status_code==200
        assert client.post(u('answer',*args),dict(question_id=q2.pk,signature=signature(q2),choice='0')).status_code==302
        p.refresh_from_db(); assert p.finished_at and p.answers.filter(is_correct=True).count()==1
        assert client.get(u('practice',*args)).status_code==200
        r=client.get(u('history',pk)+'?erros=1'); assert r.status_code==200 and q1.statement.encode() in r.content and q2.statement.encode() not in r.content
        assert client.get(u('history',second.pk)).status_code==200 and not Answer.objects.filter(practice__enrollment=e2).exists()
        assert client.post(u('start',pk,tid)).status_code==302 and Practice.objects.filter(enrollment=e,topic=topic).count()==2
        secure=Client(HTTP_HOST='localhost',enforce_csrf_checks=True); secure.force_login(student)
        assert secure.post(u('complete',pk,tid),{'action':'undo'}).status_code==403
        client.force_login(student)
        e.revoked_at=timezone.now(); e.save(update_fields=['revoked_at'])
        assert client.get(u('practice',*args)).status_code==404 and client.get(u('result',*args,a.pk)).status_code==404 and client.get(u('history',pk)).status_code==404
        assert client.get(c('mine')).status_code==200 and client.get(c('study',second.pk)).status_code==200
        print('OK - cadastro, progresso separado, retomada, exercicios, gabarito protegido, historico, CSRF e revogacao.')
        transaction.set_rollback(True)
    print('OK - dados temporarios revertidos.')
