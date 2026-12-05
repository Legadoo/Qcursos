"""Explicit, bounded deletion of unused catalogue records."""
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models.deletion import Collector
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods
from apps.courses.models import Contest, Course, CourseTopic, Enrollment
from apps.courses.views import courses_only
from apps.library.models import Subject, Topic, Video, PDF, Question
from apps.library.views import library_only
from apps.payments.models import Order
from apps.students.models import TopicProgress, Practice, Answer


def blocking_reason(kind, obj):
    if kind == 'course':
        if obj.status != Course.Status.DRAFT:
            return 'Retorne o preparatório ao rascunho antes de excluir.'
        if Enrollment.objects.filter(course=obj).exists() or Order.objects.filter(course=obj).exists():
            return 'Este preparatório possui histórico de matrículas ou pedidos. Mantenha-o em rascunho para preservar os registros.'
    elif kind == 'contest':
        if Course.objects.filter(contest=obj).exists():
            return 'Exclua os preparatórios elegíveis antes de excluir este concurso.'
    elif kind == 'subject':
        if Topic.objects.filter(subject=obj).exists():
            return 'A disciplina ainda possui assuntos. Exclua os assuntos elegíveis primeiro.'
    elif kind == 'topic':
        if obj.status != Topic.Status.DRAFT:
            return 'Retorne o assunto ao rascunho antes de excluir.'
        if Topic.objects.filter(parent=obj).exists():
            return 'O assunto possui subassuntos. Exclua-os separadamente primeiro.'
        if CourseTopic.objects.filter(topic=obj).exists():
            return 'O assunto está vinculado a um preparatório, inclusive se ele estiver em rascunho.'
        if (TopicProgress.objects.filter(topic=obj).exists() or Practice.objects.filter(topic=obj).exists()
                or Answer.objects.filter(question__topic=obj).exists()):
            return 'Existe histórico de estudo ou respostas. A exclusão foi bloqueada.'
    return ''


def context_for(kind, obj, reason=''):
    labels = {'course':'preparatório','contest':'concurso','topic':'assunto','subject':'disciplina'}
    back = {'course':reverse('courses:edit_detail',args=[obj.pk])} if kind=='course' else {}
    if kind=='topic': back['topic']=reverse('library:topic',args=[obj.pk])
    back.update(contest=reverse('courses:contests'),subject=reverse('library:subjects'))
    return dict(label=labels[kind], object_name=str(obj), back=back[kind], reason=reason,
        note={'course':'Os vínculos do edital serão removidos. Os conteúdos da biblioteca não serão apagados.',
              'contest':'Somente concursos sem preparatórios podem ser excluídos.',
              'subject':'Somente disciplinas sem assuntos podem ser excluídas.',
              'topic':'As videoaulas, questões e registros de PDFs deste assunto serão removidos. Os arquivos PDF privados serão preservados no disco para recuperação; não estarão mais disponíveis pelo cadastro excluído.'}[kind])


def delete_checked(request, kind, model, pk, success):
    if (request.GET.get('force') == '1' if request.method == 'GET' else request.POST.get('force') == 'yes'):
        from .super_deletion import super_delete
        return super_delete(request, kind, model, pk, success)
    # GET is read-only. Recheck all conditions under lock on POST.
    if request.method == 'GET':
        obj=get_object_or_404(model,pk=pk)
        reason=blocking_reason(kind,obj)
        return render(request,'management/delete_draft.html',context_for(kind,obj,reason))
    try:
        with transaction.atomic():
            obj=get_object_or_404(model.objects.select_for_update(),pk=pk)
            reason=blocking_reason(kind,obj)
            ctx=context_for(kind,obj,reason)
            if reason:
                return render(request,'management/delete_draft.html',ctx,status=409)
            if request.POST.get('confirm')!='yes':
                ctx['reason']='Confirmação obrigatória. Volte e confirme a exclusão.'
                return render(request,'management/delete_draft.html',ctx,status=400)
            # Fail closed if a new reverse relation would cause an unexpected cascade.
            allowed={'course':{Course,CourseTopic},'contest':{Contest},'subject':{Subject},'topic':{Topic,Video,PDF,Question}}[kind]
            collector=Collector(using=obj._state.db)
            collector.collect([obj])
            if (set(collector.data)-allowed or any(q.model not in allowed for q in collector.fast_deletes)
                    or any((items.exists() if hasattr(items, "exists") else bool(items))
                           for batches in collector.field_updates.values() for items in batches)):
                ctx['reason']='Há registros relacionados que precisam ser preservados.'
                return render(request,'management/delete_draft.html',ctx,status=409)
            collector.delete()  # existing audit post_delete signals record affected objects
    except IntegrityError:
        obj=get_object_or_404(model,pk=pk)
        return render(request,'management/delete_draft.html',context_for(kind,obj,'Exclusão bloqueada por vínculo ou alteração concorrente.'),status=409)
    messages.success(request,'Exclusão concluída.')
    return redirect(success)

@courses_only
@csrf_protect
@require_http_methods(['GET','POST'])
def course_delete(request,pk):
    return delete_checked(request,'course',Course,pk,'courses:index')

@courses_only
@csrf_protect
@require_http_methods(['GET','POST'])
def contest_delete(request,pk):
    return delete_checked(request,'contest',Contest,pk,'courses:contests')

@library_only
@csrf_protect
@require_http_methods(['GET','POST'])
def topic_delete(request,pk):
    return delete_checked(request,'topic',Topic,pk,'library:index')

@library_only
@csrf_protect
@require_http_methods(['GET','POST'])
def subject_delete(request,pk):
    return delete_checked(request,'subject',Subject,pk,'library:subjects')
