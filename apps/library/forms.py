from urllib.parse import urlsplit
from django import forms
from django.core.files.uploadedfile import UploadedFile
from pypdf import PdfReader
from .models import Subject, Topic, Video, PDF

MAX_PDF = 20 * 1024 * 1024

class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ['name', 'description']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}
    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if Subject.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Já existe uma disciplina com esse nome.')
        return name

class TopicForm(forms.ModelForm):
    class Meta:
        model = Topic
        fields = ['subject', 'parent', 'title', 'description', 'position']
        labels = {'subject': 'Disciplina', 'parent': 'Assunto principal (opcional)'}
        widgets = {'description': forms.Textarea(attrs={'rows': 4})}
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['parent'].queryset = Topic.objects.filter(parent__isnull=True).select_related('subject').order_by('subject__name', 'title')
        self.fields['parent'].label_from_instance = lambda t: f'{t.subject.name} — {t.title}'
        if self.instance.pk:
            self.fields['subject'].disabled = True
            self.fields['parent'].disabled = True
        self.fields['parent'].help_text = 'Deixe vazio para um assunto principal. O assunto pai precisa pertencer à mesma disciplina.'
    def clean(self):
        data = super().clean()
        subject, parent = data.get('subject'), data.get('parent')
        if subject and parent and parent.subject_id != subject.pk:
            self.add_error('parent', 'O assunto principal deve pertencer à disciplina escolhida.')
        return data

class VideoForm(forms.ModelForm):
    class Meta:
        model = Video
        fields = ['title', 'url', 'position']
    def clean_url(self):
        url = self.cleaned_data['url']
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
            raise forms.ValidationError('Informe um endereço HTTPS válido, sem credenciais no link.')
        return url

class PDFForm(forms.ModelForm):
    class Meta:
        model = PDF
        fields = ['title', 'file', 'position']
        widgets = {'file': forms.FileInput(attrs={'accept': '.pdf,application/pdf'})}
    def clean_file(self):
        upload = self.cleaned_data.get('file')
        if not isinstance(upload, UploadedFile):
            return upload  # arquivo já cadastrado, sem substituição
        if upload.size > MAX_PDF:
            raise forms.ValidationError('O PDF deve ter no máximo 20 MB.')
        try:
            upload.seek(0)
            if upload.read(5) != b'%PDF-':
                raise ValueError('header')
            upload.seek(0)
            reader = PdfReader(upload, strict=False)
            if reader.is_encrypted or len(reader.pages) < 1:
                raise ValueError('encrypted or empty')
        except Exception:
            raise forms.ValidationError('Envie um PDF legível, com pelo menos uma página e sem senha.')
        finally:
            upload.seek(0)
        return upload
