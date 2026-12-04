from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from apps.security.account_views import send_activation
from apps.security.models import ActiveLogin, PendingEmail
from apps.security.audit import record
from .views import staff_only

User = get_user_model()


class StudentForm(forms.Form):
    first_name = forms.CharField(label='Nome', max_length=150)
    last_name = forms.CharField(label='Sobrenome', max_length=150, required=False)
    email = forms.EmailField(label='E-mail', max_length=254)
    confirm_email_change = forms.BooleanField(label='Confirmo que a troca de e-mail exigirá nova confirmação e definição de senha.', required=False)

    def __init__(self, *args, student=None, **kwargs):
        self.student = student
        super().__init__(*args, **kwargs)
        if student is None:
            self.fields.pop('confirm_email_change')

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.student is not None:
            qs = qs.exclude(pk=self.student.pk)
        if qs.exists():
            raise forms.ValidationError('Este e-mail já está cadastrado.')
        return email

    def clean(self):
        data = super().clean()
        if self.student is not None and 'email' in data and data['email'] != self.student.email:
            if not data.get('confirm_email_change'):
                self.add_error('confirm_email_change', 'Confirme a nova verificação de e-mail.')
        return data


def authorize(actor, permission):
    if not actor.is_active or not actor.is_staff or not actor.has_perm('accounts.view_user') or not actor.has_perm(permission):
        raise PermissionDenied


def ensure_student(actor, target):
    # No self-edit, no staff, no superuser, no latent permissions (even for superusers in this UI).
    if actor.pk == target.pk or target.is_staff or target.is_superuser or target.groups.exists() or target.user_permissions.exists():
        raise PermissionDenied


def locked_users(actor_id, target_id=None):
    ids = {actor_id} if target_id is None else {actor_id, target_id}
    rows = {u.pk: u for u in User.objects.select_for_update().filter(pk__in=ids).order_by('pk')}
    if actor_id not in rows:
        raise PermissionDenied
    if target_id is not None and target_id not in rows:
        from django.http import Http404
        raise Http404
    return rows[actor_id], rows.get(target_id)


def queue_activation(user_id):
    def deliver():
        user = User.objects.filter(pk=user_id, is_active=False, is_staff=False, is_superuser=False, pending_email__verified_at__isnull=True, pending_email__isnull=False, pending_email__admin_blocked_at__isnull=True).first()
        if user is not None:
            send_activation(user)
    transaction.on_commit(deliver)


@staff_only
@require_http_methods(['GET', 'POST'])
def student_create(request):
    authorize(request.user, 'accounts.add_user')
    form = StudentForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                actor, _ = locked_users(request.user.pk)
                authorize(actor, 'accounts.add_user')
                student = User.objects.create_user(email=form.cleaned_data['email'], password=None, first_name=form.cleaned_data['first_name'], last_name=form.cleaned_data['last_name'], is_active=False, is_staff=False, is_superuser=False)
                PendingEmail.objects.create(user=student)
                record('model.saved', request=request, target='accounts.user', target_id=student.pk, details={'operation':'admin_student_create_pending'})
                queue_activation(student.pk)
        except IntegrityError:
            form.add_error('email', 'Não foi possível cadastrar. Confira se o e-mail já existe.')
        else:
            messages.success(request, 'Aluno cadastrado. A confirmação de e-mail foi solicitada; o acesso depende da conclusão pelo aluno.')
            return redirect('management:users')
    return render(request, 'management/student_form.html', {'form':form,'creating':True})


@staff_only
@require_http_methods(['GET', 'POST'])
def student_edit(request, pk):
    authorize(request.user, 'accounts.change_user')
    if request.method == 'POST':
        try:
            with transaction.atomic():
                actor, student = locked_users(request.user.pk, pk)
                authorize(actor, 'accounts.change_user')
                ensure_student(actor, student)
                form = StudentForm(request.POST, student=student)
                if form.is_valid():
                    email_changed = form.cleaned_data['email'] != student.email
                    student.first_name = form.cleaned_data['first_name']
                    student.last_name = form.cleaned_data['last_name']
                    student.email = form.cleaned_data['email']
                    fields = ['first_name','last_name','email']
                    if email_changed:
                        if not student.is_active:
                            state = PendingEmail.objects.filter(user=student).first()
                            if state is None or state.verified_at or student.has_usable_password():
                                PendingEmail.objects.update_or_create(user=student, defaults={'admin_blocked_at':timezone.now()})
                        student.set_unusable_password()
                        student.is_active = False
                        fields += ['password','is_active']
                    student.save(update_fields=fields)
                    if email_changed:
                        PendingEmail.objects.update_or_create(user=student, defaults={'verified_at':None, 'manual_released_at':None})
                        ActiveLogin.objects.filter(user=student).delete()
                        if not PendingEmail.objects.filter(user=student, admin_blocked_at__isnull=False).exists():
                            queue_activation(student.pk)
                    record('model.saved', request=request, target='accounts.user', target_id=student.pk, details={'operation':'admin_student_edit','email_changed':email_changed})
                    messages.success(request, 'Dados atualizados. ' + ('E-mail alterado; sessões invalidadas. A confirmação será solicitada se a conta não estiver bloqueada.' if email_changed else ''))
                    return redirect('management:users')
        except IntegrityError:
            student = get_object_or_404(User, pk=pk)
            ensure_student(request.user, student)
            form = StudentForm(request.POST, student=student)
            form.is_valid()
            form.add_error('email', 'Não foi possível salvar. Confira se o e-mail já existe.')
    else:
        student = get_object_or_404(User, pk=pk)
        ensure_student(request.user, student)
        form = StudentForm(student=student, initial={'first_name':student.first_name,'last_name':student.last_name,'email':student.email})
    return render(request, 'management/student_form.html', {'form':form,'student':student,'creating':False})
