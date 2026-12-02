from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator, RegexValidator
from django.db import models
from django.utils import timezone
from apps.library.models import Topic

class Contest(models.Model):
    name = models.CharField('Concurso / órgão', max_length=180, unique=True)
    description = models.TextField('Descrição', blank=True, max_length=4000)
    class Meta:
        ordering = ['name', 'pk']
    def __str__(self): return self.name

class Course(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'Rascunho'
        PUBLISHED = 'published', 'Publicado'
    contest = models.ForeignKey(Contest, on_delete=models.PROTECT, related_name='courses', verbose_name='Concurso')
    role = models.CharField('Cargo', max_length=180)
    edition = models.CharField('Edição / edital', max_length=100)
    title = models.CharField('Nome comercial', max_length=180)
    description = models.TextField('Descrição comercial', blank=True, max_length=6000)
    price = models.DecimalField('Preço (R$)', max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    access_days = models.PositiveIntegerField('Dias de acesso', default=90, validators=[MinValueValidator(1), MaxValueValidator(3650)])
    accent = models.CharField('Cor de destaque', max_length=7, default='#cf2838', validators=[RegexValidator(r'\A#[0-9a-fA-F]{6}\Z')])
    cover = models.BinaryField(null=True, blank=True, editable=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    topics = models.ManyToManyField(Topic, through='CourseTopic', related_name='courses')
    class Meta:
        ordering = ['-created_at', '-pk']
        permissions = [('manage_courses', 'Gerenciar concursos e matrículas')]
        constraints = [models.UniqueConstraint(fields=['contest','role','edition'], name='courses_unique_role_edition'), models.CheckConstraint(condition=models.Q(price__gte=0,access_days__gte=1,access_days__lte=3650), name='courses_price_days_valid')]
    def __str__(self): return self.title

class CourseTopic(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='curriculum')
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT, related_name='course_links')
    position = models.PositiveIntegerField('Ordem', default=0)
    class Meta:
        ordering = ['position','pk']
        constraints = [models.UniqueConstraint(fields=['course','topic'], name='courses_unique_topic')]

class Enrollment(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='course_enrollments')
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name='enrollments')
    starts_at = models.DateTimeField()
    expires_at = models.DateTimeField(db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ['-updated_at','-pk']
        constraints = [models.UniqueConstraint(fields=['user','course'], name='courses_unique_enrollment'), models.CheckConstraint(condition=models.Q(expires_at__gt=models.F('starts_at')), name='courses_enrollment_dates')]
    @classmethod
    def active(cls):
        now = timezone.now()
        return cls.objects.filter(revoked_at__isnull=True, starts_at__lte=now, expires_at__gt=now, user__is_active=True, course__status=Course.Status.PUBLISHED)
    @property
    def situation(self):
        if self.revoked_at: return 'Revogada'
        if not self.user.is_active: return 'Conta inativa'
        if self.course.status != Course.Status.PUBLISHED: return 'Curso indisponível'
        now=timezone.now()
        if self.starts_at>now: return 'Agendada'
        return 'Ativa' if self.expires_at>now else 'Expirada'
