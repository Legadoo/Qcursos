"""Student-only administrative account controls. Never grants staff privileges."""
from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import SetPasswordForm
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods
from apps.security.models import ActiveLogin, PendingEmail
from apps.security.audit import record
from .views import staff_only
from .user_management import authorize, ensure_student, locked_users, queue_activation

User = get_user_model()
PERMS = {'senha':'accounts.reset_student_password', 'liberar':'accounts.release_student',
         'bloquear':'accounts.toggle_student_active', 'reativar':'accounts.toggle_student_active'}
TITLES = {'senha':'Redefinir senha', 'liberar':'Liberar sem confirmação de e-mail',
          'bloquear':'Desativar conta', 'reativar':'Reativar ou desbloquear conta'}

class ConfirmForm(forms.Form):
    confirm = forms.BooleanField(label='Confirmo esta operação.')

class PasswordForm(SetPasswordForm):
    confirm = forms.BooleanField(label='Confirmei a identidade do aluno e autorizo esta operação.')


def available(target, pending, operation):
    blocked = bool(pending and pending.admin_blocked_at)
    if operation == 'senha':
        return target.is_active and not blocked and target.has_usable_password()
    if operation == 'liberar':
        return not target.is_active and not blocked and bool(pending and not pending.verified_at) and not target.has_usable_password()
    if operation == 'bloquear':
        return not blocked
    if operation == 'reativar':
        return not target.is_active or blocked
    return False


def page(request, target, pending, operation, form):
    return render(request, 'management/student_control.html', {'student':target, 'operation':operation,
        'heading':TITLES[operation], 'form':form, 'available':available(target,pending,operation)})


@sensitive_post_parameters('new_password1','new_password2')
@staff_only
@csrf_protect
@require_http_methods(['GET','POST'])
def student_control(request, pk, operation):
    if operation not in PERMS:
        raise Http404
    authorize(request.user, PERMS[operation])
    if request.method == 'GET':
        target = get_object_or_404(User, pk=pk)
        ensure_student(request.user,target)
        pending = PendingEmail.objects.filter(user=target).first()
        form = PasswordForm(target) if operation in ('senha','liberar') else ConfirmForm()
        return page(request,target,pending,operation,form)
    with transaction.atomic():
        actor,target = locked_users(request.user.pk,pk)
        authorize(actor,PERMS[operation])
        ensure_student(actor,target)
        pending = PendingEmail.objects.filter(user=target).first()
        if not available(target,pending,operation):
            raise PermissionDenied
        form = PasswordForm(target,request.POST) if operation in ('senha','liberar') else ConfirmForm(request.POST)
        if not form.is_valid():
            return page(request,target,pending,operation,form)
        now = timezone.now()
        if operation == 'senha':
            target.set_password(form.cleaned_data['new_password1'])
            target.save(update_fields=['password'])
        elif operation == 'liberar':
            target.set_password(form.cleaned_data['new_password1'])
            target.is_active = True
            target.save(update_fields=['password','is_active'])
            pending.manual_released_at = now
            pending.save(update_fields=['manual_released_at'])
        elif operation == 'bloquear':
            if pending is None:
                pending = PendingEmail.objects.create(user=target)
            pending.admin_blocked_at = now
            pending.save(update_fields=['admin_blocked_at'])
            target.is_active = False
            # Rotate the hash even for pending accounts to invalidate outstanding links.
            fields = ['is_active']
            if not target.has_usable_password():
                target.set_unusable_password(); fields.append('password')
            target.save(update_fields=fields)
        else:
            if pending and pending.admin_blocked_at:
                pending.admin_blocked_at = None
                pending.save(update_fields=['admin_blocked_at'])
            if target.has_usable_password():
                target.is_active = True
                target.save(update_fields=['is_active'])
            else:
                if pending is None:
                    pending = PendingEmail.objects.create(user=target)
                if pending.verified_at is not None:
                    # A credentialless account must complete new activation, not become active.
                    pending.verified_at = None
                    pending.manual_released_at = None
                    pending.save(update_fields=['verified_at','manual_released_at'])
                target.set_unusable_password()
                target.is_active = False
                target.save(update_fields=['password','is_active'])
                queue_activation(target.pk)
        ActiveLogin.objects.filter(user=target).delete()
        record('auth.password_changed' if operation == 'senha' else 'model.saved', request=request,
               target='accounts.user',target_id=target.pk,details={'operation':'admin_student_'+operation,'active':target.is_active})
    if operation == 'reativar' and not target.is_active:
        messages.success(request,'Bloqueio removido. A conta aguarda confirmação de e-mail e definição de senha; o envio foi solicitado.')
    else:
        messages.success(request,'Operação concluída. Sessões anteriores invalidadas.')
    return redirect('management:users')
