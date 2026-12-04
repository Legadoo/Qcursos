from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from .models import Topic, Question
from .views import library_only, draft_required
from .question_forms import QuestionForm, ImportForm, LETTERS

@library_only
@require_GET
def question_list(request, pk):
    topic = get_object_or_404(Topic.objects.select_related('subject'), pk=pk)
    query = request.GET.get('q','').strip()[:150]
    qs = topic.questions.defer('alternatives','explanation')
    if query:
        qs = qs.filter(statement__icontains=query)
    page = Paginator(qs, 20).get_page(request.GET.get('page'))
    first = topic.questions.values_list('pk', flat=True).first()
    return render(request,'library/questions.html', {'topic':topic,'page_obj':page,'query':query,'first_id':first})

@library_only
@require_http_methods(['GET','POST'])
def question_edit(request, pk, question_id=None):
    with transaction.atomic():
        topic = get_object_or_404(Topic.objects.select_for_update(), pk=pk)
        draft_required(topic)
        obj = get_object_or_404(Question, topic=topic, pk=question_id) if question_id else Question(topic=topic)
        form = QuestionForm(request.POST if request.method=='POST' else None, instance=obj)
        if request.method=='POST' and form.is_valid():
            form.save()
            messages.success(request,'Questão salva.')
            return redirect('library:questions', pk=pk)
    return render(request,'library/question_form.html',{'topic':topic,'form':form,'editing':bool(question_id)})

@library_only
@require_POST
def question_delete(request, pk, question_id):
    with transaction.atomic():
        topic = get_object_or_404(Topic.objects.select_for_update(), pk=pk)
        draft_required(topic)
        get_object_or_404(Question, topic=topic, pk=question_id).delete()
        messages.success(request,'Questão removida do rascunho.')
    return redirect('library:questions',pk=pk)

@library_only
@require_http_methods(['GET','POST'])
def question_import(request, pk):
    with transaction.atomic():
        topic = get_object_or_404(Topic.objects.select_for_update(), pk=pk)
        draft_required(topic)
        form = ImportForm(request.POST if request.method=='POST' else None, topic=topic)
        if request.method=='POST' and form.is_valid():
            objects=form.cleaned_data['payload']
            # Todos os objetos foram validados antes da gravação; lote atômico.
            Question.objects.bulk_create(objects,batch_size=50)
            from apps.security.audit import record
            record('questions.imported', target='library.topic', target_id=topic.pk, details={'count':len(objects)})
            messages.success(request,f'{len(objects)} questões importadas.')
            return redirect('library:questions',pk=pk)
    return render(request,'library/question_import.html',{'topic':topic,'form':form})

@library_only
@require_http_methods(['GET','POST'])
def question_preview(request, pk, question_id):
    topic = get_object_or_404(Topic.objects.select_related('subject'),pk=pk)
    item = get_object_or_404(Question,topic=topic,pk=question_id)
    preceding = Q(position__lt=item.position) | Q(position=item.position,pk__lt=item.pk)
    following = Q(position__gt=item.position) | Q(position=item.position,pk__gt=item.pk)
    qs = topic.questions.all()
    index = qs.filter(preceding).count()+1
    next_id = qs.filter(following).values_list('pk',flat=True).first()
    choices = [{'letter':c,'text':a} for c,a in zip(LETTERS,item.alternatives)]
    context = {'topic':topic,'question_id':item.pk,'statement':item.statement,'choices':choices,'index':index,'total':qs.count(),'next_id':next_id}
    status = 200
    if request.method=='POST':
        answer = request.POST.get('answer','')
        valid_letters = LETTERS[:len(choices)]
        if len(answer)!=1 or answer not in valid_letters:
            context['error']='Selecione uma alternativa válida.'
            status=400
        else:
            correct = LETTERS[item.correct_index]
            for choice in choices:
                choice['selected']=choice['letter']==answer
                choice['correct']=choice['letter']==correct
            context.update(answered=True, is_correct=answer==correct, correct_letter=correct, explanation=item.explanation)
    return render(request,'library/question_preview.html',context,status=status)
