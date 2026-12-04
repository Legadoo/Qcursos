import logging
from urllib.parse import urlsplit
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model, views as auth_views
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import render, redirect
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.views.decorators.debug import sensitive_post_parameters
from .models import PendingEmail

logger = logging.getLogger(__name__)

class ActivationToken(PasswordResetTokenGenerator):
    key_salt = 'qcurso.email.activation.v1'
    def _make_hash_value(self, user, timestamp):
        return super()._make_hash_value(user, timestamp) + str(user.is_active)

activation_token = ActivationToken()
SESSION_KEY = 'qcurso_pending_activation_v1'

class EmailForm(forms.Form):
    email = forms.EmailField(label='E-mail', max_length=254)


def safe_mail(subject, body, address):
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [address], fail_silently=False)
    except Exception as exc:
        # Never log a link, token, password or email body.
        import re
        detail = str(exc) if type(exc).__name__ == 'BrevoDeliveryError' else ''

        if re.fullmatch(r'Brevo HTTP [1-5][0-9]{2}|Brevo transport: [A-Za-z_][A-Za-z0-9_]*|Unexpected HTTP status: [1-5][0-9]{2}|Missing provider message ID\.|Only configured sender and one plain-text recipient are supported\.', detail):
            logger.warning('Falha no envio de email de conta: %s', detail)
        else:
            logger.warning('Falha no envio de email de conta: %s', type(exc).__name__)


def activation_path(user):
    return reverse('account_security:activate_link', args=[urlsafe_base64_encode(force_bytes(user.pk)), activation_token.make_token(user)])


def send_activation(user):
    link = settings.ACCOUNT_BASE_URL + activation_path(user)
    safe_mail('QCurso - Confirme seu e-mail', 'Para confirmar seu e-mail e definir sua senha, acesse:\n'+link+'\n\nO link vale por uma hora. Se nao solicitou cadastro, ignore esta mensagem.', user.email)


def pending_user(uid):
    try:
        pk = int(urlsafe_base64_decode(uid).decode())
        if pk <= 0 or pk > 9223372036854775807:
            return None
    except (ValueError, TypeError, OverflowError, UnicodeError):
        return None
    return get_user_model().objects.filter(pk=pk, is_active=False, is_superuser=False, password__startswith="!", pending_email__isnull=False, pending_email__verified_at__isnull=True, pending_email__admin_blocked_at__isnull=True).first()


def protected_response(response, form_page=False):
    response['Referrer-Policy'] = 'same-origin' if form_page else 'no-referrer'
    return response


@never_cache
@require_http_methods(['GET', 'POST'])
def resend(request):
    form = EmailForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        user = get_user_model().objects.filter(email=form.cleaned_data['email'].strip().lower(), is_active=False, is_superuser=False, password__startswith="!", pending_email__isnull=False, pending_email__verified_at__isnull=True, pending_email__admin_blocked_at__isnull=True).first()
        if user:
            send_activation(user)
        return redirect('account_security:sent')
    return render(request, 'accounts/security_form.html', {'form':form,'heading':'Reenviar confirmação','description':'Informe seu e-mail para solicitar um novo link.','action_label':'Enviar confirmação'})


@never_cache
@require_http_methods(['GET'])
def activate_link(request, uidb64, token):
    user = pending_user(uidb64)
    request.session.pop(SESSION_KEY, None)
    if user and activation_token.check_token(user, token):
        request.session[SESSION_KEY] = [uidb64, token]
    return protected_response(redirect('account_security:activate'))


@never_cache
@sensitive_post_parameters('new_password1', 'new_password2')
@require_http_methods(['GET','POST'])
def activate(request):
    pair = request.session.get(SESSION_KEY)
    user = pending_user(pair[0]) if isinstance(pair, list) and len(pair)==2 else None
    if not user or not activation_token.check_token(user, pair[1]):
        request.session.pop(SESSION_KEY, None)
        return protected_response(render(request,'accounts/activation_invalid.html'))
    form = SetPasswordForm(user, request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            locked = get_user_model().objects.select_for_update().get(pk=user.pk)
            if locked.is_active or locked.is_superuser or locked.has_usable_password() or not PendingEmail.objects.filter(user=locked, verified_at__isnull=True, admin_blocked_at__isnull=True).exists() or not activation_token.check_token(locked,pair[1]):
                request.session.pop(SESSION_KEY,None)
                return protected_response(render(request,'accounts/activation_invalid.html'))
            locked.set_password(form.cleaned_data['new_password1'])
            locked.is_active=True
            locked.save(update_fields=['password','is_active'])
            PendingEmail.objects.filter(user=locked).update(verified_at=timezone.now())
        request.session.pop(SESSION_KEY,None)
        return protected_response(redirect('account_security:activated'))
    return protected_response(render(request,'accounts/security_form.html',{'form':form,'heading':'Confirme seu e-mail','description':'Defina sua senha para ativar sua conta. Se não solicitou este cadastro, ignore o link.','action_label':'Ativar conta'}), form_page=True)


class CanonicalResetForm(PasswordResetForm):
    def save(self, **kwargs):
        parsed=urlsplit(settings.ACCOUNT_BASE_URL)
        kwargs['domain_override']=parsed.netloc
        kwargs['use_https']=parsed.scheme=='https'
        return super().save(**kwargs)

    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email, html_email_template_name=None):
        subject=''.join(render_to_string(subject_template_name,context).splitlines())
        body=render_to_string(email_template_name,context)
        safe_mail(subject,body,to_email)


class ResetRequest(auth_views.PasswordResetView):
    form_class=CanonicalResetForm
    template_name='accounts/security_form.html'
    email_template_name='accounts/reset_email.txt'
    subject_template_name='accounts/reset_subject.txt'
    success_url=reverse_lazy('account_security:reset_sent')
    extra_context={'heading':'Esqueci minha senha','description':'Informe o e-mail cadastrado.','action_label':'Enviar link de recuperação'}


class ResetConfirm(auth_views.PasswordResetConfirmView):
    template_name='accounts/reset_confirm.html'
    success_url=reverse_lazy('account_security:reset_complete')
    post_reset_login=False
    def get_user(self, uidb64):
        user = super().get_user(uidb64)
        if user is not None and self.request.method == 'POST':
            user = get_user_model().objects.select_for_update().filter(pk=user.pk).first()
        return user if user is not None and user.is_active else None

    def dispatch(self,request,*args,**kwargs):
        if request.method == 'POST':
            with transaction.atomic():
                response = super().dispatch(request,*args,**kwargs)
        else:
            response = super().dispatch(request,*args,**kwargs)
        return protected_response(
            response,
            form_page=(
                kwargs.get('token') == self.reset_url_token
                and response.status_code == 200
            )
        )


class ChangePassword(auth_views.PasswordChangeView):
    template_name='accounts/security_form.html'
    success_url=reverse_lazy('account_security:changed')
    extra_context={'heading':'Alterar minha senha','description':'Confirme a senha atual e escolha uma nova.','action_label':'Salvar nova senha'}
