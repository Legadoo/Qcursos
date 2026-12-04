import json
from urllib.parse import urlsplit, parse_qs
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction, IntegrityError
from django.db.models import Count, Q, Case, When, Value, BooleanField
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.crypto import salted_hmac, constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from apps.courses.models import Enrollment, CourseTopic
from apps.courses.access import enrollment_for, topic_for
from apps.library.models import Topic, Video
from .models import TopicProgress, Practice, Answer
from .forms import SignupForm


def allowed_links(enrollment):
    return CourseTopic.objects.filter(course_id=enrollment.course_id,topic__status=Topic.Status.PUBLISHED)


def metrics(enrollment):
    links=allowed_links(enrollment)
    total=links.count()
    done=TopicProgress.objects.filter(enrollment=enrollment,completed=True,topic_id__in=links.values('topic_id')).count()
    return {'total':total,'done':done,'percent':round(100*done/total) if total else 0}

@never_cache
@require_http_methods(['GET','POST'])
def signup(request):
    from apps.security.models import PendingEmail
    from apps.security.account_views import send_activation
    if request.user.is_authenticated: return redirect('courses:mine')
    form=SignupForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        data=form.cleaned_data
        email=data['email'].strip().lower()
        try:
            with transaction.atomic():
                user=get_user_model().objects.create_user(email=email,first_name=data['first_name'],password=None,is_active=False)
                PendingEmail.objects.create(user=user)
        except IntegrityError:
            # Uniform response; never replace credentials of existing accounts.
            pass
        else:
            send_activation(user)
        return redirect('account_security:sent')
    return render(request,'students/signup.html',{'form':form})

def metrics_batch(enrollments):
    """Compute visible progress for this page only, without per-course queries."""
    from django.db.models import F
    enrollments=list(enrollments)
    if not enrollments:
        return []
    course_ids={e.course_id for e in enrollments}
    totals=dict(CourseTopic.objects.filter(
        course_id__in=course_ids,topic__status=Topic.Status.PUBLISHED
    ).order_by().values('course_id').annotate(n=Count('pk')).values_list('course_id','n'))
    completed=dict(TopicProgress.objects.filter(
        enrollment_id__in=[e.pk for e in enrollments],completed=True,
        topic__status=Topic.Status.PUBLISHED,
        topic__course_links__course_id=F('enrollment__course_id'),
    ).order_by().values('enrollment_id').annotate(n=Count('pk')).values_list('enrollment_id','n'))
    rows=[]
    for e in enrollments:
        total=totals.get(e.course_id,0)
        done=completed.get(e.pk,0)
        rows.append({'enrollment':e,'total':total,'done':done,
                     'percent':round(100*done/total) if total else 0})
    return rows

@never_cache
@login_required
@require_GET
def mine(request):
    qs=Enrollment.active().filter(user=request.user).select_related('course','course__contest').defer('course__cover').annotate(has_cover=Case(When(course__cover__isnull=False,then=Value(True)),default=Value(False),output_field=BooleanField()))
    page=Paginator(qs,12).get_page(request.GET.get('page'))
    rows=metrics_batch(page)
    recent=TopicProgress.objects.filter(enrollment__in=qs.values('pk'),topic__status=Topic.Status.PUBLISHED,topic__course_links__course_id=models_course_ref()).select_related('topic','enrollment__course').defer('enrollment__course__cover').order_by('-visited_at','-pk').first()
    return render(request,'students/mine.html',{'page_obj':page,'rows':rows,'recent':recent})

def models_course_ref():
    from django.db.models import F
    return F('enrollment__course_id')

@never_cache
@login_required
@require_GET
def study(request,pk):
    e=enrollment_for(request.user,pk)
    links=allowed_links(e).select_related('topic','topic__subject','topic__parent')
    page=Paginator(links,30).get_page(request.GET.get('page'))
    done=set(TopicProgress.objects.filter(enrollment=e,completed=True,topic_id__in=[x.topic_id for x in page]).values_list('topic_id',flat=True))
    return render(request,'students/study.html',{'enrollment':e,'page_obj':page,'rows':[{'link':x,'done':x.topic_id in done} for x in page],**metrics(e)})

@never_cache
@login_required
@require_GET
def topic(request,pk,topic_id):
    e,obj=topic_for(request.user,pk,topic_id)
    progress,_=TopicProgress.objects.get_or_create(enrollment=e,topic=obj)
    TopicProgress.objects.filter(pk=progress.pk).update(visited_at=timezone.now())
    return render(request,'students/topic.html',{'enrollment':e,'topic':obj,'progress':progress,'videos':obj.videos.all(),'pdfs':obj.pdfs.defer('file'),'question_count':obj.questions.count(),'open_practice':Practice.objects.filter(enrollment=e,topic=obj,finished_at__isnull=True).first()})

@never_cache
@login_required
@require_POST
def complete(request,pk,topic_id):
    e,obj=topic_for(request.user,pk,topic_id)
    action=request.POST.get('action')
    if action not in ('complete','undo'): return HttpResponseBadRequest('Ação inválida.')
    TopicProgress.objects.update_or_create(enrollment=e,topic=obj,defaults={'completed':action=='complete'})
    return redirect('courses:topic',pk=pk,topic_id=topic_id)

@never_cache
@login_required
@require_GET
def watch(request,pk,topic_id,resource_id):
    e,obj=topic_for(request.user,pk,topic_id)
    v=get_object_or_404(Video,topic=obj,pk=resource_id)
    from re import fullmatch
    parts=urlsplit(v.url); vid=''
    if parts.scheme=='https':
        if parts.hostname=='youtu.be': vid=parts.path.strip('/')
        elif parts.hostname in ('youtube.com','www.youtube.com','m.youtube.com'):
            if parts.path=='/watch': vid=parse_qs(parts.query).get('v',[''])[0]
            elif parts.path.startswith(('/embed/','/shorts/')): vid=parts.path.split('/')[2]
    embed='https://www.youtube-nocookie.com/embed/'+vid if fullmatch(r'[A-Za-z0-9_-]{11}',vid) else ''
    return render(request,'students/watch.html',{'enrollment':e,'topic':obj,'video':v,'embed':embed})


def scoped_practice(request,pk,topic_id,practice_id,lock=False):
    e,obj=topic_for(request.user,pk,topic_id)
    qs=Practice.objects.filter(enrollment=e,topic=obj)
    if lock: qs=qs.select_for_update()
    return e,obj,get_object_or_404(qs,pk=practice_id)


def next_question(practice,obj):
    return obj.questions.exclude(pk__in=practice.answers.values('question_key')).order_by('position','pk').first()


def has_remaining_questions(practice,obj):
    return obj.questions.exclude(pk__in=practice.answers.values('question_key')).exists()


def signature(item):
    payload=json.dumps([item.pk,item.statement,item.alternatives,item.correct_index,item.explanation],ensure_ascii=False,separators=(',',':'))
    return salted_hmac('qcurso.student.question',payload,algorithm='sha256').hexdigest()

@never_cache
@login_required
@require_POST
def start(request,pk,topic_id):
    e,obj=topic_for(request.user,pk,topic_id)
    if not obj.questions.exists(): raise Http404
    with transaction.atomic():
        Enrollment.objects.select_for_update().get(pk=e.pk)
        e,obj=topic_for(request.user,pk,topic_id)
        practice,_=Practice.objects.get_or_create(enrollment=e,topic=obj,finished_at__isnull=True,defaults={'finished_at':None})
    return redirect('students:practice',pk=pk,topic_id=topic_id,practice_id=practice.pk)

@never_cache
@login_required
@require_GET
def practice(request,pk,topic_id,practice_id):
    e,obj,p=scoped_practice(request,pk,topic_id,practice_id)
    item=None if p.finished_at else next_question(p,obj)
    counts=p.answers.aggregate(total=Count('pk'),correct=Count('pk',filter=Q(is_correct=True)))
    ctx={'enrollment':e,'topic':obj,'practice':p,'counts':counts}
    if item:
        ctx.update(statement=item.statement,choices=list(enumerate(item.alternatives)),question_id=item.pk,signature=signature(item),total=counts['total']+obj.questions.exclude(pk__in=p.answers.values('question_key')).count())
    return render(request,'students/practice.html',ctx)

@never_cache
@login_required
@require_POST
def answer(request,pk,topic_id,practice_id):
    with transaction.atomic():
        e,obj,p=scoped_practice(request,pk,topic_id,practice_id,lock=True)
        if p.finished_at: return redirect('students:practice',pk=pk,topic_id=topic_id,practice_id=p.pk)
        raw=request.POST.get('question_id','')
        if not raw.isascii() or not raw.isdigit() or len(raw)>18: return HttpResponseBadRequest('Questão inválida.')
        old=p.answers.filter(question_key=int(raw)).first()
        if old: return redirect('students:result',pk=pk,topic_id=topic_id,practice_id=p.pk,answer_id=old.pk)
        item=next_question(p,obj)
        if not item or item.pk!=int(raw) or not constant_time_compare(request.POST.get('signature',''),signature(item)):
            return HttpResponseBadRequest('A questão mudou. Volte e atualize a página.')
        raw_choice=request.POST.get('choice','')
        if raw_choice not in [str(i) for i in range(len(item.alternatives))]: return HttpResponseBadRequest('Escolha uma alternativa válida.')
        idx=int(raw_choice)
        a=Answer.objects.create(practice=p,question=item,question_key=item.pk,statement=item.statement,alternatives=item.alternatives,selected_index=idx,correct_index=item.correct_index,explanation=item.explanation,is_correct=idx==item.correct_index)
        TopicProgress.objects.get_or_create(enrollment=e,topic=obj)
        TopicProgress.objects.filter(enrollment=e,topic=obj).update(visited_at=timezone.now())
        if not has_remaining_questions(p,obj): p.finished_at=timezone.now(); p.save(update_fields=['finished_at'])
    return redirect('students:result',pk=pk,topic_id=topic_id,practice_id=p.pk,answer_id=a.pk)

@never_cache
@login_required
@require_POST
def finish(request,pk,topic_id,practice_id):
    with transaction.atomic():
        e,obj,p=scoped_practice(request,pk,topic_id,practice_id,lock=True)
        if not p.finished_at and not has_remaining_questions(p,obj):
            p.finished_at=timezone.now(); p.save(update_fields=['finished_at'])
    return redirect('students:practice',pk=pk,topic_id=topic_id,practice_id=p.pk)

@never_cache
@login_required
@require_GET
def result(request,pk,topic_id,practice_id,answer_id):
    e,obj,p=scoped_practice(request,pk,topic_id,practice_id)
    a=get_object_or_404(p.answers,pk=answer_id)
    return render(request,'students/result.html',{'enrollment':e,'topic':obj,'practice':p,'answer':a,'choices':list(enumerate(a.alternatives))})

@never_cache
@login_required
@require_GET
def history(request,pk):
    e=enrollment_for(request.user,pk)
    qs=Answer.objects.filter(practice__enrollment=e,practice__topic_id__in=allowed_links(e).values('topic_id')).select_related('practice__topic','practice').defer('alternatives','explanation','selected_index','correct_index')
    errors=request.GET.get('erros')=='1'
    if errors: qs=qs.filter(is_correct=False)
    page=Paginator(qs,20).get_page(request.GET.get('page'))
    return render(request,'students/history.html',{'enrollment':e,'page_obj':page,'errors':errors})

@never_cache
@login_required
@require_GET
def question_hub(request):
    active=Enrollment.active().filter(user=request.user)
    qs=CourseTopic.objects.filter(course_id__in=active.values('course_id'),topic__status=Topic.Status.PUBLISHED,topic__questions__isnull=False).select_related('course','topic','topic__subject').defer('course__cover').annotate(question_count=Count('topic__questions',distinct=True)).order_by('course__title','position','pk')
    q=request.GET.get('q','').strip()[:150]
    if q: qs=qs.filter(Q(topic__title__icontains=q)|Q(topic__subject__name__icontains=q)|Q(course__title__icontains=q))
    page=Paginator(qs,25).get_page(request.GET.get('page'))
    return render(request,'students/question_hub.html',{'page_obj':page,'q':q})
