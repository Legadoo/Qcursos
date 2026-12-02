from datetime import timedelta
from functools import wraps
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction, IntegrityError
from django.db.models import Q, Count, BooleanField, Case, When, Value
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from apps.management.views import staff_only
from apps.library.models import Topic, PDF, Video
from apps.library.pdf_reader import page_count, render_page, ReaderBusy, ReaderError
import pypdfium2 as pdfium
from .models import Contest, Course, CourseTopic, Enrollment
from .forms import ContestForm, CourseForm, LinkForm, EnrollmentForm
from .access import enrollment_for, topic_for


def courses_only(view):
    @staff_only
    @wraps(view)
    def protected(request,*args,**kwargs):
        if not request.user.has_perm('courses.manage_courses'): raise PermissionDenied
        return view(request,*args,**kwargs)
    return protected

def catalog_query():
    return Course.objects.filter(status=Course.Status.PUBLISHED).select_related('contest').defer('cover').annotate(has_cover=Case(When(cover__isnull=False,then=Value(True)),default=Value(False),output_field=BooleanField()))

def page(request, qs, size=25):
    return Paginator(qs,size).get_page(request.GET.get('page'))

def form_page(request,form,heading,back):
    return render(request,'courses/form.html',dict(form=form,heading=heading,back=back))

@courses_only
@require_GET
def index(request):
    q=request.GET.get('q','').strip()[:150]
    qs=Course.objects.select_related('contest').defer('cover')
    if q: qs=qs.filter(Q(title__icontains=q)|Q(contest__name__icontains=q)|Q(role__icontains=q)|Q(edition__icontains=q))
    return render(request,'courses/index.html',dict(page_obj=page(request,qs),q=q))

@courses_only
@require_GET
def contests(request):
    return render(request,'courses/contests.html',dict(page_obj=page(request,Contest.objects.annotate(course_count=Count('courses')).order_by('name','pk'))))

@courses_only
@require_http_methods(['GET','POST'])
def contest_edit(request,pk=None):
    obj=get_object_or_404(Contest,pk=pk) if pk else None
    form=ContestForm(request.POST if request.method=='POST' else None,instance=obj)
    if request.method=='POST' and form.is_valid():
        try:
            with transaction.atomic(): form.save()
        except IntegrityError: form.add_error(None,'Concurso já cadastrado.')
        else: return redirect('courses:contests')
    return form_page(request,form,'Editar concurso' if pk else 'Novo concurso',reverse('courses:contests'))

@courses_only
@require_http_methods(['GET','POST'])
def course_edit(request,pk=None):
    with transaction.atomic():
        obj=get_object_or_404(Course.objects.select_for_update(),pk=pk) if pk else None
        form=CourseForm(request.POST if request.method=='POST' else None,request.FILES if request.method=='POST' else None,instance=obj)
        if request.method=='POST' and form.is_valid():
            try:
                with transaction.atomic(): saved=form.save()
            except IntegrityError: form.add_error(None,'Já existe um preparatório para este concurso, cargo e edição.')
            else: return redirect('courses:edit_detail',pk=saved.pk)
    return form_page(request,form,'Editar preparatório' if pk else 'Novo preparatório',reverse('courses:index'))

@courses_only
@require_GET
def edit_detail(request,pk):
    course=get_object_or_404(Course.objects.select_related('contest').defer('cover'),pk=pk)
    q=request.GET.get('q','').strip()[:150]
    links=course.curriculum.select_related('topic','topic__subject','topic__parent').all()
    candidates=Topic.objects.filter(status=Topic.Status.PUBLISHED).exclude(course_links__course_id=pk).select_related('subject','parent')
    if q: candidates=candidates.filter(Q(title__icontains=q)|Q(subject__name__icontains=q)|Q(parent__title__icontains=q))
    return render(request,'courses/edit_detail.html',dict(course=course,links=links,page_obj=page(request,candidates,20),q=q))

@courses_only
@require_POST
def curriculum(request,pk):
    with transaction.atomic():
        course=get_object_or_404(Course.objects.select_for_update(),pk=pk)
        if course.status!=Course.Status.DRAFT: raise PermissionDenied('Retorne o preparatório ao rascunho para alterar o edital.')
        form=LinkForm(request.POST)
        if not form.is_valid(): messages.error(request,'Assunto ou ordem inválidos.'); return redirect('courses:edit_detail',pk=pk)
        tid=form.cleaned_data['topic_id']; action=request.POST.get('action'); position=form.cleaned_data['position']
        if action=='add':
            topic=get_object_or_404(Topic,pk=tid,status=Topic.Status.PUBLISHED)
            CourseTopic.objects.get_or_create(course=course,topic=topic,defaults={'position':position})
        elif action in ('remove','order'):
            link=get_object_or_404(CourseTopic,course=course,topic_id=tid)
            if action=='remove': link.delete()
            else: link.position=position; link.save(update_fields=['position'])
        else: raise Http404
    return redirect('courses:edit_detail',pk=pk)

@courses_only
@require_POST
def status(request,pk):
    with transaction.atomic():
        course=get_object_or_404(Course.objects.select_for_update(),pk=pk)
        action=request.POST.get('action')
        if action=='publish':
            if not course.curriculum.exists() or course.curriculum.exclude(topic__status=Topic.Status.PUBLISHED).exists():
                messages.error(request,'Selecione pelo menos um assunto publicado; todos os assuntos vinculados devem estar publicados.')
                return redirect('courses:edit_detail',pk=pk)
            course.status=Course.Status.PUBLISHED
        elif action=='draft': course.status=Course.Status.DRAFT
        else: raise Http404
        course.save(update_fields=['status','updated_at'])
    return redirect('courses:edit_detail',pk=pk)

@courses_only
@require_http_methods(['GET','POST'])
def enrollments(request,pk):
    course=get_object_or_404(Course.objects.defer('cover'),pk=pk)
    form=EnrollmentForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            course=get_object_or_404(Course.objects.select_for_update(),pk=pk)
            if course.status!=Course.Status.PUBLISHED: form.add_error(None,'Publique o preparatório antes de conceder acesso.')
            else:
                user=get_user_model().objects.filter(email__iexact=form.cleaned_data['email'].strip(),is_active=True).first()
                if not user: form.add_error('email','Conta ativa não encontrada.')
                else:
                    now=timezone.now(); days=form.cleaned_data['days'] or course.access_days
                    obj=Enrollment.objects.filter(course=course,user=user).first()
                    if obj and obj.revoked_at is None and obj.expires_at>now and obj.starts_at<=now:
                        if request.POST.get('action') != 'renew':
                            messages.info(request,'Esta matrícula já está ativa. Use Renovar para acrescentar dias.')
                            return redirect('courses:enrollments',pk=pk)
                        obj.expires_at+=timedelta(days=days)
                    elif obj:
                        obj.starts_at=now; obj.expires_at=now+timedelta(days=days); obj.revoked_at=None
                    else: obj=Enrollment(course=course,user=user,starts_at=now,expires_at=now+timedelta(days=days))
                    obj.updated_by=request.user; obj.save()
                    messages.success(request,'Matrícula concedida ou renovada manualmente.')
                    return redirect('courses:enrollments',pk=pk)
    q=request.GET.get('q','').strip()[:150]
    qs=Enrollment.objects.filter(course=course).select_related('user','course').defer('course__cover','user__password')
    if q: qs=qs.filter(user__email__icontains=q)
    return render(request,'courses/enrollments.html',dict(course=course,form=form,page_obj=page(request,qs),q=q))

@courses_only
@require_POST
def revoke(request,pk,enrollment_id):
    with transaction.atomic():
        get_object_or_404(Course.objects.select_for_update(),pk=pk)
        obj=get_object_or_404(Enrollment.objects.select_for_update(),pk=enrollment_id,course_id=pk)
        if obj.revoked_at is None:
            obj.revoked_at=timezone.now(); obj.updated_by=request.user; obj.save(update_fields=['revoked_at','updated_by','updated_at'])
    return redirect('courses:enrollments',pk=pk)

@require_GET
def catalog(request):
    q=request.GET.get('q','').strip()[:150]; qs=catalog_query()
    if q: qs=qs.filter(Q(title__icontains=q)|Q(role__icontains=q)|Q(contest__name__icontains=q))
    return render(request,'courses/catalog.html',dict(page_obj=page(request,qs,24),q=q))

@never_cache
@require_GET
def detail(request,pk):
    course=get_object_or_404(catalog_query(),pk=pk)
    owned=request.user.is_authenticated and Enrollment.active().filter(user_id=request.user.pk,course=course).exists()
    return render(request,'courses/detail.html',dict(course=course,owned=owned,links=course.curriculum.filter(topic__status=Topic.Status.PUBLISHED).select_related('topic','topic__subject','topic__parent')))

@never_cache
@require_GET
def cover(request,pk):
    qs=Course.objects.filter(pk=pk)
    if not (request.user.is_authenticated and request.user.is_active and request.user.is_staff and request.user.has_perm('courses.manage_courses')): qs=qs.filter(status=Course.Status.PUBLISHED)
    data=qs.values_list('cover',flat=True).first()
    if not data: raise Http404
    return HttpResponse(bytes(data),content_type='image/jpeg',headers={'X-Content-Type-Options':'nosniff'})

@never_cache
@login_required
@require_GET
def mine(request):
    qs=Enrollment.active().filter(user=request.user).select_related('course','course__contest').defer('course__cover')
    return render(request,'courses/mine.html',dict(page_obj=page(request,qs)))

@never_cache
@login_required
@require_GET
def study(request,pk):
    enrollment=enrollment_for(request.user,pk)
    links=CourseTopic.objects.filter(course_id=pk,topic__status=Topic.Status.PUBLISHED).select_related('topic','topic__subject','topic__parent')
    return render(request,'courses/study.html',dict(enrollment=enrollment,links=links))

@never_cache
@login_required
@require_GET
def topic(request,pk,topic_id):
    enrollment,obj=topic_for(request.user,pk,topic_id)
    return render(request,'courses/topic.html',dict(enrollment=enrollment,topic=obj,videos=obj.videos.all(),pdfs=obj.pdfs.defer('file'),question_count=obj.questions.count()))

@never_cache
@login_required
@require_GET
def video(request,pk,topic_id,resource_id):
    enrollment,obj=topic_for(request.user,pk,topic_id)
    resource=get_object_or_404(Video,topic=obj,pk=resource_id)
    # External service: URL protection beyond QCurso requires a provider with signed playback.
    from urllib.parse import urlsplit
    if urlsplit(resource.url).scheme!='https': raise Http404
    return redirect(resource.url)

@never_cache
@login_required
@require_GET
def reader(request,pk,topic_id,resource_id):
    enrollment,obj=topic_for(request.user,pk,topic_id)
    pdf=get_object_or_404(PDF,topic=obj,pk=resource_id)
    raw=request.GET.get('pagina','1')
    if not raw.isascii() or not raw.isdigit() or len(raw)>9: raise Http404
    number=int(raw)
    try: total=page_count(pdf.file)
    except ReaderBusy: return HttpResponse('Leitor ocupado. Tente novamente.',status=503,headers={'Retry-After':'3'})
    except (ReaderError,pdfium.PdfiumError,OSError): raise Http404
    if not 1<=number<=total: raise Http404
    return render(request,'courses/reader.html',dict(pdf=pdf,course_id=pk,number=number,total=total,previous=number-1 if number>1 else None,next_page=number+1 if number<total else None))

@never_cache
@login_required
@require_GET
def pdf_page(request,pk,topic_id,resource_id,number):
    enrollment,obj=topic_for(request.user,pk,topic_id)
    pdf=get_object_or_404(PDF,topic=obj,pk=resource_id)
    try: data=render_page(pdf.file,number,request.user.pk)
    except ReaderBusy: return HttpResponse('Leitor ocupado. Tente novamente.',status=503,headers={'Retry-After':'3'})
    except (ReaderError,pdfium.PdfiumError,OSError,IndexError): raise Http404
    return HttpResponse(data,content_type='image/jpeg',headers={'X-Content-Type-Options':'nosniff','Cross-Origin-Resource-Policy':'same-origin','Cache-Control':'private, no-store, no-cache, max-age=0'})
