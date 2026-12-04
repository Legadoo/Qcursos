import os
from urllib.parse import urlsplit
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured


def account_email_settings(debug, base_dir):
    mode=os.getenv('ACCOUNT_EMAIL_MODE','file' if debug else 'smtp').strip().lower()
    base=os.getenv('ACCOUNT_BASE_URL','http://127.0.0.1:8000' if debug else '').strip().rstrip('/')
    try:
        parts=urlsplit(base)
        valid=parts.scheme in ('http','https') and parts.hostname and not (parts.username or parts.password or parts.path or parts.query or parts.fragment) and not any(c.isspace() for c in base)
        if parts.port is not None and not 1<=parts.port<=65535: valid=False
    except ValueError:
        valid=False
    if not valid or (not debug and parts.scheme!='https'):
        raise ImproperlyConfigured('ACCOUNT_BASE_URL deve ser uma origem valida; HTTPS obrigatorio em producao.')
    if mode not in ('file','smtp','brevo') or (mode=='file' and not debug):
        raise ImproperlyConfigured('ACCOUNT_EMAIL_MODE invalido para este ambiente.')
    sender=os.getenv('ACCOUNT_EMAIL_FROM','').strip() or ('QCurso <nao-responda@example.invalid>' if mode=='file' else '')
    result={'ACCOUNT_BASE_URL':base,'PASSWORD_RESET_TIMEOUT':3600,'DEFAULT_FROM_EMAIL':sender,'EMAIL_TIMEOUT':10,'EMAIL_BACKEND':'django.core.mail.backends.filebased.EmailBackend','EMAIL_FILE_PATH':Path(base_dir)/'logs'/'account_emails'}
    if mode=='smtp':
        host=os.getenv('ACCOUNT_SMTP_HOST','').strip()
        user=os.getenv('ACCOUNT_SMTP_USER','').strip()
        password=os.getenv('ACCOUNT_SMTP_PASSWORD','')
        port=int(os.getenv('ACCOUNT_SMTP_PORT','587'))
        tls=os.getenv('ACCOUNT_SMTP_TLS','1')=='1'
        ssl=os.getenv('ACCOUNT_SMTP_SSL','0')=='1'
        if not all((host,user,password,sender)) or not (tls ^ ssl) or not 1<=port<=65535:
            raise ImproperlyConfigured('Configure SMTP autenticado com TLS ou SSL e remetente valido.')
        result.update(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',EMAIL_HOST=host,EMAIL_HOST_USER=user,EMAIL_HOST_PASSWORD=password,EMAIL_PORT=port,EMAIL_USE_TLS=tls,EMAIL_USE_SSL=ssl)
    if mode=='brevo':
        key=os.getenv('ACCOUNT_BREVO_API_KEY','').strip()
        if not key or not sender or any(c.isspace() for c in key):
            raise ImproperlyConfigured('Configure ACCOUNT_BREVO_API_KEY e ACCOUNT_EMAIL_FROM.')
        result.update(EMAIL_BACKEND='apps.security.brevo_backend.EmailBackend',ACCOUNT_BREVO_API_KEY=key)
    return result
