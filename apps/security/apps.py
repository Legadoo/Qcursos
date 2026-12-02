from django.apps import AppConfig

class SecurityConfig(AppConfig):
    name = 'apps.security'
    verbose_name = 'Segurança'

    def ready(self):
        from . import signals  # noqa: F401
