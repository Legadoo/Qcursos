from django.db import models

COLORS = [('#cf2838', 'Vermelho QCurso'), ('#2563eb', 'Azul'), ('#6d28d9', 'Roxo'), ('#047857', 'Verde'), ('#9a3412', 'Laranja escuro')]

class Branding(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    name = models.CharField('Nome exibido', max_length=40, default='QCurso')
    headline = models.CharField('Título da página inicial', max_length=110, default='Seu futuro começa com preparação.')
    tagline = models.CharField('Descrição da página inicial', max_length=220, default='Videoaulas, materiais de estudo e questões direcionadas para o seu próximo concurso.')
    primary_color = models.CharField('Cor dos botões', max_length=7, choices=COLORS, default='#cf2838')
    logo = models.BinaryField(null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Identidade visual'
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name='management_branding_singleton')]
