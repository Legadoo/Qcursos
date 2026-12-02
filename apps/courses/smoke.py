from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from pypdf import PdfWriter
from apps.library.models import Subject, Topic, PDF, Video, Question
from .models import Contest, Course, CourseTopic, Enrollment


def run():
    User=get_user_model(); suffix=uuid4().hex
    def url(name,*args): return reverse('courses:'+name,args=args)
    with TemporaryDirectory(prefix='qcurso_courses_test_') as temp, override_settings(ALLOWED_HOSTS=['localhost'],MEDIA_ROOT=temp), transaction.atomic():
        admin=User.objects.create_superuser(email=f'a-{suffix}@example.invalid',password=uuid4().hex)
        student=User.objects.create_user(email=f's-{suffix}@example.invalid')
        other=User.objects.create_user(email=f'o-{suffix}@example.invalid')
        staff=User.objects.create_user(email=f't-{suffix}@example.invalid',is_staff=True)
        c=Client(HTTP_HOST='localhost'); c.force_login(admin)
        assert c.get(url('index')).status_code==200
        assert c.post(url('contest_create'),{'name':'Teste '+suffix}).status_code==302
        contest=Contest.objects.get(name='Teste '+suffix)
        data=dict(contest=contest.pk,role='Agente',edition='2026',title='Preparatório '+suffix,description='Descrição pública',price='97.00',access_days=90,accent='#2563eb')
        buf=BytesIO(); Image.new('RGB',(40,30),'blue').save(buf,format='PNG')
        data['cover_upload']=SimpleUploadedFile('capa.png',buf.getvalue(),content_type='image/png')
        assert c.post(url('create'),data).status_code==302
        course=Course.objects.get(title='Preparatório '+suffix); pk=course.pk
        second=Course.objects.create(contest=contest,role='Fiscal',edition='2026',title='Fiscal '+suffix,price=147,access_days=120)
        assert c.get(url('edit_detail',pk)).status_code==200
        assert c.post(url('status',pk),{'action':'publish'}).status_code==302
        course.refresh_from_db(); assert course.status=='draft'
        public=Client(HTTP_HOST='localhost')
        assert public.get(url('detail',pk)).status_code==404
        assert public.get(url('cover',pk)).status_code==404
        assert c.get(url('cover',pk)).content.startswith(b'\xff\xd8')
        subject=Subject.objects.create(name='Teste '+suffix)
        parent=Topic.objects.create(subject=subject,title='Principal '+suffix)
        child=Topic.objects.create(subject=subject,parent=parent,title='Subassunto '+suffix)
        private=Topic.objects.create(subject=subject,title='Rascunho '+suffix)
        video=Video.objects.create(topic=parent,title='VIDEO_PRIVADO_'+suffix,url='https://example.com/video')
        question=Question.objects.create(topic=child,statement='Enunciado '+suffix,alternatives=['A','B'],correct_index=0,explanation='EXPLICACAO_PRIVADA_'+suffix)
        writer=PdfWriter(); writer.add_blank_page(width=200,height=300); out=BytesIO(); writer.write(out)
        pdf=PDF(topic=parent,title='Material protegido'); pdf.file.save('test.pdf',ContentFile(out.getvalue()),save=True)
        other_pdf=PDF(topic=child,title='Outro material'); other_pdf.file.save('test.pdf',ContentFile(out.getvalue()),save=True)
        parent.publish(); child.publish()
        assert c.post(url('curriculum',pk),{'topic_id':private.pk,'position':10,'action':'add'}).status_code==404
        for course_id,topic_id in [(pk,parent.pk),(second.pk,child.pk),(second.pk,parent.pk)]:
            assert c.post(url('curriculum',course_id),{'topic_id':topic_id,'position':10,'action':'add'}).status_code==302
        assert c.post(url('curriculum',pk),{'topic_id':parent.pk,'position':10,'action':'add'}).status_code==302
        assert CourseTopic.objects.filter(course=course).count()==1
        assert c.post(url('status',pk),{'action':'publish'}).status_code==302
        assert c.post(url('status',second.pk),{'action':'publish'}).status_code==302
        course.refresh_from_db(); assert course.status=='published'
        assert c.post(url('curriculum',pk),{'topic_id':child.pk,'position':20,'action':'add'}).status_code==403
        assert public.get(url('catalog')).status_code==200
        assert public.get('/').status_code==200
        detail=public.get(url('detail',pk)); assert detail.status_code==200 and video.title.encode() not in detail.content and child.title.encode() not in detail.content
        assert public.get(url('cover',pk)).status_code==200
        print('OK - concurso, capa, precos, catalogo, publicacao e selecao granular.')
        for user in (student,staff):
            public.force_login(user); assert public.get(url('index')).status_code==403
        public.logout(); assert public.get(url('study',pk)).status_code==302
        public.force_login(student); assert public.get(url('study',pk)).status_code==404
        assert c.get(url('enrollments',pk)).status_code==200
        assert c.post(url('enrollments',pk),{'email':student.email,'days':30}).status_code==302
        enrollment=Enrollment.objects.get(user=student,course=course)
        assert enrollment.expires_at>timezone.now()+timedelta(days=29)
        initial_expiry=enrollment.expires_at
        assert c.post(url('enrollments',pk),{'email':student.email,'days':30,'action':'grant'}).status_code==302
        enrollment.refresh_from_db(); assert enrollment.expires_at==initial_expiry
        assert c.post(url('enrollments',pk),{'email':student.email,'days':10,'action':'renew'}).status_code==302
        enrollment.refresh_from_db(); assert enrollment.expires_at==initial_expiry+timedelta(days=10)
        assert public.get(url('mine')).status_code==200
        assert public.get(url('study',pk)).status_code==200
        assert public.get(url('study',second.pk)).status_code==404
        assert public.get(url('topic',pk,parent.pk)).status_code==200
        assert public.get(url('topic',pk,child.pk)).status_code==404
        assert public.get(url('video',pk,parent.pk,video.pk)).status_code==302
        assert public.get(url('video',second.pk,parent.pk,video.pk)).status_code==404
        read=url('reader',pk,parent.pk,pdf.pk); image=url('pdf_page',pk,parent.pk,pdf.pk,1)
        assert public.get(read).status_code==200
        response=public.get(image); assert response.status_code==200 and response['Content-Type']=='image/jpeg' and 'no-store' in response['Cache-Control'] and response.content.startswith(b'\xff\xd8')
        assert public.get(url('reader',pk,parent.pk,other_pdf.pk)).status_code==404
        assert public.get(url('pdf_page',pk,child.pk,other_pdf.pk,1)).status_code==404
        assert public.get(url('pdf_page',second.pk,parent.pk,pdf.pk,1)).status_code==404
        assert public.get(url('pdf_page',pk,parent.pk,pdf.pk,2)).status_code==404
        assert public.get('/media/'+pdf.file.name).status_code==404
        assert public.get('/private_media/'+pdf.file.name).status_code==404
        assert public.get(reverse('library:pdf_download',args=[parent.pk,pdf.pk])).status_code==403
        public.force_login(other); assert public.get(image).status_code==404
        assert c.post(url('enrollments',pk),{'email':other.email,'days':30}).status_code==302
        other_image=public.get(image); assert other_image.status_code==200 and other_image.content!=response.content
        public.force_login(student)
        assert c.post(url('enrollments',second.pk),{'email':student.email,'days':30}).status_code==302
        assert public.get(url('study',second.pk)).status_code==200
        child_view=public.get(url('topic',second.pk,child.pk)); assert child_view.status_code==200 and question.explanation.encode() not in child_view.content
        assert public.get(url('pdf_page',second.pk,parent.pk,pdf.pk,1)).status_code==200
        assert public.get(url('pdf_page',pk,child.pk,other_pdf.pk,1)).status_code==404
        second_enrollment=Enrollment.objects.get(user=student,course=second)
        assert c.post(url('revoke',second.pk,second_enrollment.pk)).status_code==302
        assert public.get(url('study',second.pk)).status_code==404 and public.get(image).status_code==200
        print('OK - matricula por produto, isolamento de assuntos e PDF rasterizado com marca individual.')
        public.force_login(student)
        enrollment.expires_at=timezone.now()-timedelta(seconds=1); enrollment.starts_at=timezone.now()-timedelta(days=2); enrollment.save()
        assert public.get(image).status_code==404
        assert c.post(url('enrollments',pk),{'email':student.email,'days':30}).status_code==302
        assert public.get(image).status_code==200
        assert c.post(url('revoke',pk,enrollment.pk)).status_code==302
        assert public.get(read).status_code==404 and public.get(image).status_code==404
        assert c.post(url('enrollments',pk),{'email':student.email,'days':30}).status_code==302
        parent.unpublish(); assert public.get(image).status_code==404
        parent.publish(); assert public.get(image).status_code==200
        assert c.post(url('status',pk),{'action':'draft'}).status_code==302
        assert public.get(image).status_code==404 and public.get(url('detail',pk)).status_code==404
        secure=Client(HTTP_HOST='localhost',enforce_csrf_checks=True); secure.force_login(admin)
        assert secure.post(url('status',pk),{'action':'publish'}).status_code==403
        c.force_login(admin)
        assert c.get(url('status',pk)).status_code==405
        print('OK - expiracao, revogacao, rascunho, CSRF e metodos HTTP.')
        transaction.set_rollback(True)
    print('OK - registros de teste revertidos e armazenamento temporario removido.')
