"""Explicit, bounded delegation for the management panel. No superuser creation."""
from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods
from apps.security.account_views import send_activation
from apps.security.models import ActiveLogin, PendingEmail
from apps.security.audit import record
from .views import staff_only
from .user_management import StudentForm, ensure_student, locked_users

User = get_user_model()
DELEGATE = 'accounts.delegate_administrators'
LABELS = {
    'accounts.view_user': 'Consultar usuários',
    'accounts.add_user': 'Cadastrar alunos',
    'accounts.change_user': 'Editar dados dos alunos',
    'library.manage_library': 'Gerenciar biblioteca e questões',
    'courses.manage_courses': 'Gerenciar concursos e matrículas',
    'payments.manage_payments': 'Gerenciar financeiro',
    'accounts.reset_student_password': 'Redefinir senha de aluno',
    'accounts.release_student': 'Liberar aluno sem confirmação de e-mail',
    'accounts.toggle_student_active': 'Ativar e bloquear aluno',
    DELEGATE: 'Autorizar delegação de administradores (somente superadmin concede)',
}


def allowed(actor, operation):
    if not (actor.is_active and actor.is_staff and actor.has_perm('accounts.view_user')):
        return False
    if actor.is_superuser:
        return True
    required = 'accounts.add_user' if operation == 'create' else 'accounts.change_user'
    return actor.has_perm(DELEGATE) and actor.has_perm(required)


def authorize(actor, operation):
    if not allowed(actor, operation):
        raise PermissionDenied


def permission_choices(actor):
    # Only an allowlist of capabilities actually enforced by the existing panel.
    return [(code, label) for code, label in LABELS.items()
            if actor.is_superuser or (code != DELEGATE and actor.has_perm(code))]


def resolve_permissions(actor, selected):
    selected = set(selected)
    if not selected or not selected <= {code for code, _ in permission_choices(actor)}:
        raise PermissionDenied
    result = []
    for code in sorted(selected):
        app, codename = code.split('.', 1)
        if code == DELEGATE:
            if not actor.is_superuser:
                raise PermissionDenied
            # Provision this one capability on demand; no schema migration.
            p, _ = Permission.objects.get_or_create(content_type=ContentType.objects.get_for_model(User), codename=codename, defaults={'name':'Delegar administradores QCurso'})
        else:
            qs = Permission.objects.filter(content_type__app_label=app, codename=codename)
            if qs.count() != 1:
                raise PermissionDenied
            p = qs.get()
        result.append(p)
    return result


def direct_codes(target):
    return {f'{app}.{code}' for app, code in target.user_permissions.values_list('content_type__app_label','codename')}


def editable_admin(actor, target):
    if target.pk == actor.pk or not target.is_staff or target.is_superuser or target.groups.exists():
        return False
    existing = direct_codes(target)
    if not existing <= LABELS.keys():
        return False
    # Never allow ordinary admins to edit a peer, a superior or another delegator.
    if actor.is_superuser:
        return True
    own = {code for code in LABELS if actor.has_perm(code)}
    return DELEGATE not in existing and existing < own


def eligible_student(actor, target):
    ensure_student(actor, target)
    # Unverified / manually released / inactive accounts must not gain staff access.
    return (target.is_active and target.has_usable_password() and
            PendingEmail.objects.filter(user=target, verified_at__isnull=False).exists())


class PermissionForm(forms.Form):
    permissions = forms.MultipleChoiceField(label='Permissões', widget=forms.CheckboxSelectMultiple, required=True)

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['permissions'].choices = permission_choices(actor)

    def clean_permissions(self):
        codes = set(self.cleaned_data['permissions'])
        if DELEGATE in codes and not {'accounts.view_user','accounts.add_user','accounts.change_user'} <= codes:
            raise forms.ValidationError('Para delegar administradores, selecione também consultar, cadastrar e editar usuários.')
        if {'accounts.add_user','accounts.change_user','accounts.reset_student_password','accounts.release_student','accounts.toggle_student_active'} & codes and 'accounts.view_user' not in codes:
            raise forms.ValidationError('Cadastrar ou editar alunos exige consultar usuários.')
        return sorted(codes)


class AdminCreateForm(PermissionForm, StudentForm):
    pass


def form_page(request, form, operation, target=None):
    return render(request, 'management/admin_form.html', {'form':form,'operation':operation,'target':target})


def save_grants(request, actor, target, codes, operation):
    permissions = resolve_permissions(actor, codes)
    target.user_permissions.set(permissions)
    ActiveLogin.objects.filter(user=target).delete()
    record('permissions.changed',request=request,target='accounts.user',target_id=target.pk,
           details={'operation':operation,'granted':sorted(codes)})


def deliver_admin_activation(pk):
    def deliver():
        target = User.objects.filter(pk=pk,is_active=False,is_staff=True,is_superuser=False,
                                     pending_email__verified_at__isnull=True,pending_email__isnull=False).first()
        if target and not target.has_usable_password():
            send_activation(target)
    transaction.on_commit(deliver)


@staff_only
@csrf_protect
@require_http_methods(['GET','POST'])
def admin_create(request):
    authorize(request.user,'create')
    form=AdminCreateForm(request.POST if request.method=='POST' else None,actor=request.user)
    if request.method=='POST':
        try:
            with transaction.atomic():
                actor,_=locked_users(request.user.pk)
                authorize(actor,'create')
                form=AdminCreateForm(request.POST,actor=actor)
                if form.is_valid():
                    target=User.objects.create_user(email=form.cleaned_data['email'],password=None,
                        first_name=form.cleaned_data['first_name'],last_name=form.cleaned_data['last_name'],
                        is_staff=True,is_superuser=False,is_active=False)
                    PendingEmail.objects.create(user=target)
                    save_grants(request,actor,target,form.cleaned_data['permissions'],'admin_create_pending')
                    deliver_admin_activation(target.pk)
                    messages.success(request,'Administrador cadastrado. Ativação e definição de senha dependem da confirmação do e-mail.')
                    return redirect('management:users')
        except IntegrityError:
            form.add_error('email','Não foi possível cadastrar. Confira se o e-mail já existe.')
    return form_page(request,form,'create')


@staff_only
@csrf_protect
@require_http_methods(['GET','POST'])
def admin_promote(request,pk):
    authorize(request.user,'promote')
    if request.method=='POST':
        with transaction.atomic():
            actor,target=locked_users(request.user.pk,pk)
            authorize(actor,'promote')
            if not eligible_student(actor,target):
                raise PermissionDenied
            form=PermissionForm(request.POST,actor=actor)
            if form.is_valid():
                target.is_staff=True
                target.save(update_fields=['is_staff'])
                save_grants(request,actor,target,form.cleaned_data['permissions'],'admin_promote')
                messages.success(request,'Aluno promovido. Ele deverá entrar novamente para usar o painel.')
                return redirect('management:users')
    else:
        target=get_object_or_404(User,pk=pk)
        if not eligible_student(request.user,target):
            raise PermissionDenied
        form=PermissionForm(actor=request.user)
    return form_page(request,form,'promote',target)


@staff_only
@csrf_protect
@require_http_methods(['GET','POST'])
def admin_permissions(request,pk):
    authorize(request.user,'edit')
    if request.method=='POST':
        with transaction.atomic():
            actor,target=locked_users(request.user.pk,pk)
            authorize(actor,'edit')
            if not editable_admin(actor,target):
                raise PermissionDenied
            form=PermissionForm(request.POST,actor=actor)
            if form.is_valid():
                save_grants(request,actor,target,form.cleaned_data['permissions'],'admin_permissions_update')
                messages.success(request,'Permissões atualizadas. Sessão anterior encerrada.')
                return redirect('management:users')
    else:
        target=get_object_or_404(User,pk=pk)
        if not editable_admin(request.user,target):
            raise PermissionDenied
        form=PermissionForm(actor=request.user,initial={'permissions':sorted(direct_codes(target))})
    return form_page(request,form,'edit',target)
