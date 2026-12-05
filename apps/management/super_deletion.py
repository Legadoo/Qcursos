"""Explicit destructive catalogue operation for active superusers only."""
import hashlib
import json
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from apps.courses.models import Contest, Course, CourseTopic, Enrollment
from apps.library.models import Subject, Topic, Video, PDF, Question
from apps.payments.models import Order, Payment
from apps.students.models import TopicProgress, Practice, Answer
from apps.security.models import AuditEvent

MODELS=(Contest,Course,CourseTopic,Enrollment,Subject,Topic,Video,PDF,Question,Order,Payment,TopicProgress,Practice,Answer)
LABELS={Contest:'Concursos',Course:'Preparatórios',CourseTopic:'Vínculos de edital',Enrollment:'Matrículas',Subject:'Disciplinas',Topic:'Assuntos e subassuntos',Video:'Videoaulas',PDF:'Registros de PDFs',Question:'Questões',Order:'Pedidos',Payment:'Registros de pagamentos',TopicProgress:'Progressos',Practice:'Sessões de questões',Answer:'Respostas'}
SALT='qcurso.13g2.super-delete'
class Changed(Exception): pass

def ids(qs): return list(qs.order_by('pk').values_list('pk',flat=True))
def plan(kind,obj):
    selected={m:[] for m in MODELS}
    if kind in ('contest','course'):
        if kind=='contest':
            selected[Contest]=[obj.pk]
            selected[Course]=ids(Course.objects.filter(contest=obj))
        else: selected[Course]=[obj.pk]
        c=selected[Course]
        selected[CourseTopic]=ids(CourseTopic.objects.filter(course_id__in=c))
        selected[Enrollment]=ids(Enrollment.objects.filter(course_id__in=c))
        selected[Order]=ids(Order.objects.filter(Q(course_id__in=c)|Q(enrollment_id__in=selected[Enrollment])))
        selected[Payment]=ids(Payment.objects.filter(order_id__in=selected[Order]))
        selected[TopicProgress]=ids(TopicProgress.objects.filter(enrollment_id__in=selected[Enrollment]))
        selected[Practice]=ids(Practice.objects.filter(enrollment_id__in=selected[Enrollment]))
        selected[Answer]=ids(Answer.objects.filter(practice_id__in=selected[Practice]))
    else:
        if kind=='subject':
            selected[Subject]=[obj.pk]
            topics=set(ids(Topic.objects.filter(subject=obj)))
        else: topics={obj.pk}
        # Follow all descendants, even if an older import created a deeper tree.
        frontier=topics.copy()
        while frontier:
            frontier=set(ids(Topic.objects.filter(parent_id__in=frontier)))-topics
            topics.update(frontier)
        t=selected[Topic]=sorted(topics)
        for m in (CourseTopic,Video,PDF,Question,TopicProgress,Practice):
            selected[m]=ids(m.objects.filter(topic_id__in=t))
        selected[Answer]=ids(Answer.objects.filter(Q(practice_id__in=selected[Practice])|Q(question_id__in=selected[Question])))
    # A shared course itself is never removed by a library deletion. If its last
    # curriculum link disappears, return it to draft to prevent selling an empty course.
    impacted=ids(Course.objects.filter(curriculum__pk__in=selected[CourseTopic]).distinct().exclude(pk__in=selected[Course]))
    empty=[]
    if impacted:
        remaining=set(CourseTopic.objects.filter(course_id__in=impacted).exclude(pk__in=selected[CourseTopic]).values_list('course_id',flat=True))
        empty=ids(Course.objects.filter(pk__in=set(impacted)-remaining,status=Course.Status.PUBLISHED))
    live=Order.objects.filter(pk__in=selected[Order],live=True).count()
    counts={m._meta.label_lower:len(pks) for m,pks in selected.items() if pks}
    payload={'ids':{m._meta.label_lower:pks for m,pks in selected.items()},'impacted':impacted,'empty':empty,'live':live,
        'courses':list(Course.objects.filter(pk__in=selected[Course]+impacted).order_by('pk').values_list('pk','status')),
        'orders':list(Order.objects.filter(pk__in=selected[Order]).order_by('pk').values_list('pk','status','live')),
        'topics':list(Topic.objects.filter(pk__in=selected[Topic]).order_by('pk').values_list('pk','status'))}
    fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return selected,impacted,empty,live,counts,fingerprint

def assert_super(user):
    if not (user.is_authenticated and user.is_active and user.is_staff and user.is_superuser): raise PermissionDenied

def lock_tables():
    if connection.vendor!='postgresql': raise Changed('Exclusão completa disponível somente no PostgreSQL.')
    # Lock catalogue/history tables in one deterministic order. NOWAIT fails closed
    # on concurrent writers rather than deleting a different set than the preview.
    names=', '.join(connection.ops.quote_name(n) for n in sorted(m._meta.db_table for m in MODELS))
    with connection.cursor() as cur: cur.execute('LOCK TABLE '+names+' IN SHARE ROW EXCLUSIVE MODE NOWAIT')

def remove_exact(model,pks):
    if not pks: return
    total,details=model.objects.filter(pk__in=pks).delete()
    if total!=len(pks) or details!={model._meta.label:len(pks)}:
        raise Changed('Foram detectados vínculos inesperados. Nenhum registro foi excluído.')

def execute(selected,empty):
    for model in (Answer,Practice,TopicProgress,Payment,Order,Enrollment,CourseTopic,Video,PDF,Question,Course):
        remove_exact(model,selected[model])
    # The parent FK is PROTECT: remove the leaves first; reject a malformed cycle.
    left=set(selected[Topic])
    while left:
        parents=set(Topic.objects.filter(pk__in=left,parent_id__in=left).values_list('parent_id',flat=True))
        leaves=sorted(left-parents)
        if not leaves: raise Changed('Hierarquia de assuntos inválida; exclusão cancelada.')
        remove_exact(Topic,leaves);left.difference_update(leaves)
    remove_exact(Subject,selected[Subject]);remove_exact(Contest,selected[Contest])
    for course in Course.objects.filter(pk__in=empty):
        course.status=Course.Status.DRAFT;course.save(update_fields=['status','updated_at'])

def super_delete(request,kind,model,pk,success):
    from .draft_deletion import context_for
    assert_super(request.user)
    def display(reason='',status=200):
        obj=get_object_or_404(model,pk=pk)
        selected,impacted,empty,live,counts,fingerprint=plan(kind,obj)
        ctx=context_for(kind,obj)
        ctx.update(reason=reason, rows=[(LABELS[m],len(p)) for m,p in selected.items() if p], affected=len(impacted), emptied=len(empty), live=live,
            preview=signing.dumps([str(request.user.pk),kind,pk,fingerprint],salt=SALT))
        return render(request,'management/delete_complete.html',ctx,status=status)
    if request.method=='GET': return display()
    if request.POST.get('confirmation')!='EXCLUIR' or request.POST.get('backup')!='yes':
        return display('Digite EXCLUIR e confirme o backup recente.',400)
    try:
        preview=signing.loads(request.POST.get('preview',''),salt=SALT,max_age=600)
    except (signing.BadSignature,TypeError,ValueError): return display('Confirmação expirada ou inválida. Confira novamente.',409)
    try:
        with transaction.atomic():
            actor=get_object_or_404(get_user_model().objects.select_for_update(),pk=request.user.pk)
            assert_super(actor)
            if not check_password(request.POST.get('password',''),actor.password):
                return display('Senha atual incorreta.',403)
            lock_tables()
            obj=get_object_or_404(model.objects.select_for_update(),pk=pk)
            selected,impacted,empty,live,counts,fingerprint=plan(kind,obj)
            if preview!=[str(actor.pk),kind,pk,fingerprint]: raise Changed('Os registros mudaram desde a confirmação. Confira os novos totais.')
            execute(selected,empty)
            # Mandatory summary audit in the same transaction, no credentials.
            AuditEvent.objects.create(event='model.deleted',actor_id=str(actor.pk),target=model._meta.label_lower,target_id=str(pk),
                route=request.resolver_match.view_name if request.resolver_match else '',request_id=getattr(request,'qcurso_audit_id',None),
                details={'operation':'superadmin_complete_delete','counts':counts,'affected_courses':len(impacted),'courses_to_draft':len(empty),'live_orders':live})
    except Changed as exc: return display(str(exc),409)
    except DatabaseError: return display('Exclusão cancelada por vínculo, concorrência ou falha de banco. Nenhum registro foi excluído.',409)
    messages.success(request,'Exclusão completa realizada. Consulte a auditoria.')
    return redirect(success)
