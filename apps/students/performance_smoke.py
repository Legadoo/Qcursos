"""Local performance regression, using temporary rows and generated PDFs only."""
from datetime import timedelta
from io import BytesIO
from time import perf_counter
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from apps.courses.models import Contest, Course, CourseTopic, Enrollment
from apps.library.models import Subject, Topic, Video
from apps.students.models import TopicProgress
from apps.students.views import metrics, metrics_batch
from apps.library import pdf_reader
from PIL import Image, ImageChops


def measure(fn):
    start=perf_counter()
    with CaptureQueriesContext(connection) as queries:
        result=fn()
    return result,len(queries),(perf_counter()-start)*1000


def run():
    suffix=uuid4().hex
    with transaction.atomic():
        user=get_user_model().objects.create_user(email='perf-'+suffix+'@example.invalid')
        other=get_user_model().objects.create_user(email='perf-other-'+suffix+'@example.invalid')
        contest=Contest.objects.create(name='Perf '+suffix)
        subject=Subject.objects.create(name='Perf '+suffix)
        topic=Topic.objects.create(subject=subject,title='Published '+suffix)
        draft=Topic.objects.create(subject=subject,title='Draft '+suffix)
        outside=Topic.objects.create(subject=subject,title='Outside '+suffix)
        for t in (topic,outside):
            Video.objects.create(topic=t,title='Video',url='https://example.com/video')
            t.publish()
        now=timezone.now()
        enrollments=[]
        for i in range(12):
            course=Course.objects.create(contest=contest,role='Perf '+str(i),edition='1',title='Perf',price=1,status='published')
            if i!=11:
                CourseTopic.objects.create(course=course,topic=topic)
            CourseTopic.objects.create(course=course,topic=draft)
            e=Enrollment.objects.create(user=user,course=course,starts_at=now,expires_at=now+timedelta(days=30))
            enrollments.append(e)
            if i%2==0:
                TopicProgress.objects.create(enrollment=e,topic=topic,completed=True)
            TopicProgress.objects.create(enrollment=e,topic=draft,completed=True)
            TopicProgress.objects.create(enrollment=e,topic=outside,completed=True)
        other_e=Enrollment.objects.create(user=other,course=enrollments[1].course,starts_at=now,expires_at=now+timedelta(days=30))
        TopicProgress.objects.create(enrollment=other_e,topic=topic,completed=True)
        baseline,n0,t0=measure(lambda:[{'enrollment':e,**metrics(e)} for e in enrollments])
        actual,n1,t1=measure(lambda:metrics_batch(enrollments))
        assert actual==baseline,(actual,baseline)
        assert n0==24 and n1==2,(n0,n1)
        assert actual[0]['done']==1 and actual[1]['done']==0 and actual[-1]['total']==0
        _,nempty,_=measure(lambda:metrics_batch([]))
        assert nempty==0
        one,n_one,_=measure(lambda:metrics_batch(enrollments[:1]))
        assert one==baseline[:1] and n_one==2
        print(f'OK - metricas: {n0} -> {n1} consultas; {t0:.1f} -> {t1:.1f} ms (amostra local, nao teste de carga).')
        transaction.set_rollback(True)
    # No private files; generate synthetic PDF entirely in memory.
    buf=BytesIO(); Image.new('RGB',(900,1200),'white').save(buf,format='PDF')
    class Field:
        def open(self,mode): return BytesIO(buf.getvalue())
    f=Field()
    assert pdf_reader.page_count(f)==1
    a=pdf_reader.render_page(f,1,123456)
    b=pdf_reader.render_page(f,1,654321)
    assert a.startswith(b'\xff\xd8') and a!=b
    with Image.open(BytesIO(a)) as im1, Image.open(BytesIO(b)) as im2:
        assert im1.size==im2.size and max(im1.size)<=pdf_reader.MAX_SIDE+60
        assert ImageChops.difference(im1.convert('RGB'),im2.convert('RGB')).getbbox()
    try: pdf_reader.render_page(f,2,123456)
    except IndexError: pass
    else: raise AssertionError('Pagina inexistente aceita')
    assert pdf_reader.RENDER_SLOTS.acquire(blocking=False), 'Slot nao liberado apos erro'
    pdf_reader.RENDER_SLOTS.release()
    print('OK - JPEG individual, limite de pagina e liberacao de slot apos erro.')
    print('OK - dados sinteticos revertidos; nenhum email, pagamento ou PDF real.')
