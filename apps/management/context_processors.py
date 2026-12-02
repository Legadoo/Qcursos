from django.db.models import BooleanField, Case, Value, When
from .models import Branding, COLORS

def branding(request):
    # A consulta não transfere os bytes da imagem.
    default = Branding()
    data = Branding.objects.filter(pk=1).annotate(
        has_logo=Case(When(logo__isnull=False, then=Value(True)), default=Value(False), output_field=BooleanField())
    ).values('name', 'headline', 'tagline', 'primary_color', 'has_logo').first()
    if data is None:
        data = {k: getattr(default, k) for k in ('name', 'headline', 'tagline', 'primary_color')}
        data['has_logo'] = False
    if data['primary_color'] not in dict(COLORS):
        data['primary_color'] = default.primary_color
    return {'qc_brand': data}
