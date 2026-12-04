from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.urls import reverse, resolve
from django.core.management import call_command


class Command(BaseCommand):
    help = 'Revisao local sem exibir credenciais nem fazer requisicoes externas.'

    def handle(self, *args, **options):
        required = ['django.middleware.csrf.CsrfViewMiddleware', 'django.contrib.auth.middleware.AuthenticationMiddleware', 'apps.security.middleware.SecurityMiddleware', 'apps.security.audit.AuditMiddleware']
        checks = {
            'CSRF e autenticacao presentes': all(x in settings.MIDDLEWARE for x in required),
            'Middleware de auditoria antes da sessao unica': all(x in settings.MIDDLEWARE for x in required) and settings.MIDDLEWARE.index(required[3]) < settings.MIDDLEWARE.index(required[2]),
            'Hosts sem wildcard global': bool(settings.ALLOWED_HOSTS) and '*' not in settings.ALLOWED_HOSTS,
            'Origens CSRF sem wildcard': all('*' not in x for x in settings.CSRF_TRUSTED_ORIGINS),
            'PostgreSQL': connection.vendor == 'postgresql',
            'Cookie de sessao HttpOnly': settings.SESSION_COOKIE_HTTPONLY,
        }
        for name, args in [('management:audit',[]),('payments:finance',[]),('payments:webhook',[]),('library:pdf_download',[1,1]),('courses:pdf_page',[1,1,1,1]),('account_security:activate',[])]:
            try: checks['Rota '+name] = resolve(reverse(name,args=args)).view_name == name
            except Exception: checks['Rota '+name] = False
        for title, ok in checks.items(): self.stdout.write(('OK - ' if ok else 'FALHA - ')+title)
        self.stdout.write('--- Pendencias de producao (avisos locais, nao alterados) ---')
        for title, ok in [('DEBUG desativado', not settings.DEBUG),('Cookies HTTPS',settings.CSRF_COOKIE_SECURE and settings.SESSION_COOKIE_SECURE),('HSTS ativo',settings.SECURE_HSTS_SECONDS>0),('Redirecionamento HTTPS',settings.SECURE_SSL_REDIRECT)]:
            self.stdout.write(('OK - ' if ok else 'PENDENTE - ')+title)
        if not all(checks.values()): raise CommandError('Revisao encontrou falhas; verificar antes de prosseguir.')
        self.stdout.write('Revisao basica aprovada. Nao equivale a pentest ou homologacao.')
