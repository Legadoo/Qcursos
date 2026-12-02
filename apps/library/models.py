import uuid
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


def pdf_path(instance, filename):
    return f'library/{instance.topic_id}/{uuid.uuid4().hex}.pdf'


class Subject(models.Model):
    name = models.CharField('Nome', max_length=120, unique=True)
    description = models.TextField('Descrição', blank=True, max_length=3000)
    class Meta:
        ordering = ['name', 'pk']
        constraints = [models.UniqueConstraint(Lower('name'), name='library_subject_name_ci')]
    def __str__(self):
        return self.name


class Topic(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'Rascunho'
        PUBLISHED = 'published', 'Publicado'
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name='topics')
    parent = models.ForeignKey('self', on_delete=models.PROTECT, related_name='children', null=True, blank=True)
    title = models.CharField('Título', max_length=180)
    description = models.TextField('Descrição', blank=True, max_length=5000)
    position = models.PositiveIntegerField('Ordem', default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['subject__name', 'position', 'title', 'pk']
        permissions = [('manage_library', 'Gerenciar biblioteca de conteúdos')]
        indexes = [models.Index(fields=['subject', 'status', 'position'], name='library_topic_catalog_idx')]
        constraints = [models.CheckConstraint(condition=(models.Q(status='draft', published_at__isnull=True) | models.Q(status='published', published_at__isnull=False)), name='library_topic_status_date')]
    def __str__(self):
        return self.title
    def clean(self):
        super().clean()
        if self.parent_id and (self.parent_id == self.pk or self.parent.subject_id != self.subject_id or self.parent.parent_id):
            raise ValidationError({'parent': 'Escolha um assunto principal da mesma disciplina.'})
    def has_publishable_content(self):
        # Ponto de integração da Etapa 07: incluir questões válidas aqui.
        return self.questions.exists() or self.videos.exists() or any(p.file and p.file.storage.exists(p.file.name) for p in self.pdfs.only("file"))
    def publish(self):
        if not self.has_publishable_content():
            raise ValidationError('Adicione pelo menos uma videoaula, um PDF válido ou uma questão válida.')
        self.status = self.Status.PUBLISHED
        self.published_at = timezone.now()
        self.save(update_fields=['status', 'published_at', 'updated_at'])
    def unpublish(self):
        self.status = self.Status.DRAFT
        self.published_at = None
        self.save(update_fields=['status', 'published_at', 'updated_at'])


class Video(models.Model):
    topic = models.ForeignKey(Topic, on_delete=models.CASCADE, related_name='videos')
    title = models.CharField('Título', max_length=180)
    url = models.URLField('Link HTTPS', max_length=2000)
    position = models.PositiveIntegerField('Ordem', default=0)
    class Meta:
        ordering = ['position', 'pk']
    def __str__(self):
        return self.title


class PDF(models.Model):
    topic = models.ForeignKey(Topic, on_delete=models.CASCADE, related_name='pdfs')
    title = models.CharField('Título', max_length=180)
    file = models.FileField('Arquivo PDF', upload_to=pdf_path, max_length=250)
    position = models.PositiveIntegerField('Ordem', default=0)
    class Meta:
        ordering = ['position', 'pk']
    def __str__(self):
        return self.title

class Question(models.Model):
    topic = models.ForeignKey(Topic, on_delete=models.CASCADE, related_name='questions')
    statement = models.TextField('Enunciado', max_length=12000)
    alternatives = models.JSONField('Alternativas', default=list)
    correct_index = models.PositiveSmallIntegerField('Índice do gabarito')
    explanation = models.TextField('Explicação', max_length=12000)
    position = models.PositiveIntegerField('Ordem', default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['position', 'pk']
        indexes = [models.Index(fields=['topic', 'position', 'id'], name='library_question_order_idx')]
        constraints = [models.CheckConstraint(condition=models.Q(correct_index__gte=0, correct_index__lt=10), name='library_question_correct_range')]

    def __str__(self):
        return self.statement[:80]

    def clean(self):
        super().clean()
        errors = {}
        if not isinstance(self.statement, str) or not self.statement.strip():
            errors['statement'] = 'Informe o enunciado.'
        if not isinstance(self.explanation, str) or not self.explanation.strip():
            errors['explanation'] = 'Informe a explicação.'
        choices = self.alternatives
        if not isinstance(choices, list) or not 2 <= len(choices) <= 10 or any(not isinstance(a, str) or not a.strip() or len(a) > 4000 for a in choices):
            errors['alternatives'] = 'Informe de 2 a 10 alternativas não vazias, com até 4000 caracteres cada.'
        elif len({a.strip().casefold() for a in choices}) != len(choices):
            errors['alternatives'] = 'As alternativas devem ser diferentes.'
        elif type(self.correct_index) is not int or not 0 <= self.correct_index < len(choices):
            errors['correct_index'] = 'O gabarito deve corresponder a uma alternativa cadastrada.'
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)
