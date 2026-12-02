from functools import wraps
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction, IntegrityError
from django.db.models import Count, Q, OuterRef, Subquery, IntegerField
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from apps.management.views import staff_only
from .models import Subject, Topic, Video, PDF, Question
from .forms import SubjectForm, TopicForm, VideoForm, PDFForm


def library_only(view):
    @staff_only
    @wraps(view)
    def protected(request, *args, **kwargs):
        if not request.user.has_perm('library.manage_library'):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return protected


def edit_form(request, form, title, back, note=''):
    return render(request, 'library/form.html', {'form': form, 'heading': title, 'back': back, 'note': note})


def draft_required(topic):
    if topic.status != Topic.Status.DRAFT:
        raise PermissionDenied('Volte o assunto para rascunho antes de alterar os recursos.')


@library_only
@require_GET
def index(request):
    query = request.GET.get('q', '').strip()[:150]
    subject = request.GET.get('subject', '')
    status = request.GET.get('status', '')
    def resource_count(model):
        return Coalesce(Subquery(model.objects.filter(topic_id=OuterRef('pk')).order_by().values('topic_id').annotate(n=Count('pk')).values('n'), output_field=IntegerField()), 0)
    qs = Topic.objects.select_related('subject', 'parent').annotate(video_count=resource_count(Video), pdf_count=resource_count(PDF), question_count=resource_count(Question))
    if query:
        qs = qs.filter(Q(title__icontains=query) | Q(subject__name__icontains=query) | Q(parent__title__icontains=query))
    if subject.isascii() and subject.isdigit() and len(subject) <= 18:
        qs = qs.filter(subject_id=int(subject))
    if status in Topic.Status.values:
        qs = qs.filter(status=status)
    subjects = Subject.objects.all()
    counts = Topic.objects.aggregate(total=Count('pk'), drafts=Count('pk', filter=Q(status='draft')), published=Count('pk', filter=Q(status='published')))
    return render(request, 'library/index.html', {'page_obj': Paginator(qs, 25).get_page(request.GET.get('page')), 'subjects': subjects, 'query': query, 'subject_filter': subject, 'status_filter': status, 'counts': counts})


@library_only
@require_GET
def subjects(request):
    qs = Subject.objects.annotate(topic_count=Count('topics')).order_by('name', 'pk')
    return render(request, 'library/subjects.html', {'page_obj': Paginator(qs, 30).get_page(request.GET.get('page'))})


@library_only
@require_http_methods(['GET', 'POST'])
def subject_edit(request, pk=None):
    from django.urls import reverse
    obj = get_object_or_404(Subject, pk=pk) if pk else None
    form = SubjectForm(request.POST if request.method == 'POST' else None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            form.add_error('name', 'Já existe uma disciplina com esse nome.')
        else:
            messages.success(request, 'Disciplina salva.')
            return redirect('library:subjects')
    return edit_form(request, form, 'Editar disciplina' if obj else 'Nova disciplina', reverse('library:subjects'))


@library_only
@require_http_methods(['GET', 'POST'])
def topic_create(request):
    from django.urls import reverse
    form = TopicForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        obj = form.save()
        messages.success(request, 'Rascunho criado. Adicione os recursos quando quiser.')
        return redirect('library:topic', pk=obj.pk)
    return edit_form(request, form, 'Novo assunto ou subassunto', reverse('library:index'), 'O assunto será salvo como rascunho, mesmo sem recursos.')


@library_only
@require_GET
def topic_detail(request, pk):
    topic = get_object_or_404(Topic.objects.select_related('subject', 'parent'), pk=pk)
    return render(request, 'library/topic.html', {'topic': topic, 'videos': topic.videos.all(), 'pdfs': topic.pdfs.all(), 'children': topic.children.all(), 'can_publish': topic.has_publishable_content(), 'question_count': topic.questions.count()})


@library_only
@require_http_methods(['GET', 'POST'])
def topic_edit(request, pk):
    from django.urls import reverse
    with transaction.atomic():
        topic = get_object_or_404(Topic.objects.select_for_update(), pk=pk)
        draft_required(topic)
        form = TopicForm(request.POST if request.method == 'POST' else None, instance=topic)
        if request.method == 'POST' and form.is_valid():
            form.save()
            messages.success(request, 'Rascunho atualizado.')
            return redirect('library:topic', pk=pk)
    return edit_form(request, form, 'Editar assunto', reverse('library:topic', args=[pk]))


@library_only
@require_POST
def change_status(request, pk):
    with transaction.atomic():
        topic = get_object_or_404(Topic.objects.select_for_update(), pk=pk)
        action = request.POST.get('action')
        if action == 'publish' and topic.status == Topic.Status.DRAFT:
            try:
                topic.publish()
            except ValidationError as exc:
                messages.error(request, exc.messages[0])
            else:
                messages.success(request, 'Assunto publicado na biblioteca.')
        elif action == 'draft' and topic.status == Topic.Status.PUBLISHED:
            topic.unpublish()
            messages.success(request, 'Assunto retornou ao rascunho.')
        else:
            messages.error(request, 'Ação inválida para a situação atual.')
    return redirect('library:topic', pk=pk)


@library_only
@require_http_methods(['GET', 'POST'])
def resource_edit(request, pk, kind, resource_id=None):
    from django.urls import reverse
    if kind not in ('video', 'pdf'):
        raise Http404
    model, form_class = (Video, VideoForm) if kind == 'video' else (PDF, PDFForm)
    with transaction.atomic():
        topic = get_object_or_404(Topic.objects.select_for_update(), pk=pk)
        draft_required(topic)
        obj = get_object_or_404(model, pk=resource_id, topic=topic) if resource_id else model(topic=topic)
        old_file = obj.file.name if kind == 'pdf' and obj.pk else None
        form = form_class(request.POST if request.method == 'POST' else None, request.FILES if request.method == 'POST' else None, instance=obj)
        if request.method == 'POST' and form.is_valid():
            saved = form.save()
            if old_file and old_file != saved.file.name:
                storage = saved.file.storage
                transaction.on_commit(lambda: storage.delete(old_file), robust=True)
            messages.success(request, 'Recurso salvo.')
            return redirect('library:topic', pk=pk)
    label = 'videoaula' if kind == 'video' else 'PDF'
    return edit_form(request, form, ('Editar ' if resource_id else 'Adicionar ') + label, reverse('library:topic', args=[pk]), 'PDFs ficam em armazenamento privado; limite de 20 MB por arquivo.' if kind == 'pdf' else 'Informe um link HTTPS. Não faremos download nem transmissão do vídeo pela VPS.')


@library_only
@require_POST
def resource_delete(request, pk, kind, resource_id):
    if kind not in ('video', 'pdf'):
        raise Http404
    with transaction.atomic():
        topic = get_object_or_404(Topic.objects.select_for_update(), pk=pk)
        draft_required(topic)
        obj = get_object_or_404(Video if kind == 'video' else PDF, pk=resource_id, topic=topic)
        if kind == 'pdf':
            storage, name = obj.file.storage, obj.file.name
            transaction.on_commit(lambda: storage.delete(name), robust=True)
        obj.delete()
        messages.success(request, 'Recurso removido do rascunho.')
    return redirect('library:topic', pk=pk)


@library_only
@require_GET
def pdf_download(request, pk, resource_id):
    # Legacy route name retained for existing links; returns HTML, never a PDF.
    from .pdf_reader import page_count, ReaderBusy, ReaderError
    import pypdfium2 as pdfium
    from django.http import HttpResponse
    obj = get_object_or_404(PDF, pk=resource_id, topic_id=pk)
    raw = request.GET.get('pagina', '1')
    if not raw.isascii() or not raw.isdigit() or len(raw) > 9:
        raise Http404
    number = int(raw)
    try:
        total = page_count(obj.file)
    except ReaderBusy:
        return HttpResponse('Leitor ocupado. Tente novamente.', status=503, headers={'Retry-After':'3'})
    except (FileNotFoundError, ReaderError, pdfium.PdfiumError, OSError):
        raise Http404('Material indisponível.')
    if not 1 <= number <= total:
        raise Http404
    return render(request, 'library/pdf_reader.html', {
        'pdf': obj, 'number': number, 'total': total,
        'previous': number-1 if number > 1 else None,
        'next_page': number+1 if number < total else None,
    })


@library_only
@require_GET
def pdf_page(request, pk, resource_id, number):
    from .pdf_reader import render_page, ReaderBusy, ReaderError
    import pypdfium2 as pdfium
    from django.http import HttpResponse
    obj = get_object_or_404(PDF, pk=resource_id, topic_id=pk)
    try:
        data = render_page(obj.file, number, request.user.pk)
    except ReaderBusy:
        return HttpResponse('Leitor ocupado. Tente novamente.', status=503, headers={'Retry-After':'3'})
    except (FileNotFoundError, ReaderError, pdfium.PdfiumError, OSError, IndexError):
        raise Http404('Página indisponível.')
    return HttpResponse(data, content_type='image/jpeg', headers={
        'X-Content-Type-Options':'nosniff',
        'Cross-Origin-Resource-Policy':'same-origin',
        'Cache-Control':'private, no-store, no-cache, max-age=0',
    })
