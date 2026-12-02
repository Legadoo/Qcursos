from django.core.management.base import BaseCommand
from django.core.management import call_command
from django.utils import timezone
from apps.security.models import AttemptWindow
from apps.security.middleware import WINDOW_SECONDS

class Command(BaseCommand):
    help = 'Remove expired throttle records and Django sessions.'

    def handle(self, *args, **options):
        window = int(timezone.now().timestamp()) // WINDOW_SECONDS
        count, _ = AttemptWindow.objects.filter(window__lt=window-1).delete()
        call_command('clearsessions')
        self.stdout.write(self.style.SUCCESS(f'Registros de limitacao removidos: {count}'))
