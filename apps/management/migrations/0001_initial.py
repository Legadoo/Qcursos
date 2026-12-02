from django.db import migrations, models

class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name='Branding',
            fields=[
                ('id', models.PositiveSmallIntegerField(default=1, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(default='QCurso', max_length=40, verbose_name='Nome exibido')),
                ('headline', models.CharField(default='Seu futuro começa com preparação.', max_length=110, verbose_name='Título da página inicial')),
                ('tagline', models.CharField(default='Videoaulas, materiais de estudo e questões direcionadas para o seu próximo concurso.', max_length=220, verbose_name='Descrição da página inicial')),
                ('primary_color', models.CharField(choices=[('#cf2838', 'Vermelho QCurso'), ('#2563eb', 'Azul'), ('#6d28d9', 'Roxo'), ('#047857', 'Verde'), ('#9a3412', 'Laranja escuro')], default='#cf2838', max_length=7, verbose_name='Cor dos botões')),
                ('logo', models.BinaryField(blank=True, editable=False, null=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={'verbose_name': 'Identidade visual', 'constraints': [models.CheckConstraint(condition=models.Q(id=1), name='management_branding_singleton')]},
        ),
    ]
