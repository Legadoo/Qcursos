from io import BytesIO
from django import forms
from PIL import Image, ImageOps, UnidentifiedImageError
from .models import Contest, Course

class ContestForm(forms.ModelForm):
    class Meta:
        model=Contest
        fields=['name','description']

class CourseForm(forms.ModelForm):
    cover_upload=forms.FileField(label='Capa (PNG, JPEG ou WebP, até 2 MB)', required=False, widget=forms.ClearableFileInput(attrs={'accept':'image/png,image/jpeg,image/webp'}))
    clear_cover=forms.BooleanField(label='Remover capa', required=False)
    class Meta:
        model=Course
        fields=['contest','role','edition','title','description','price','access_days','accent']
        widgets={'accent':forms.TextInput(attrs={'type':'color'}), 'description':forms.Textarea(attrs={'rows':4})}
    def clean_cover_upload(self):
        upload=self.cleaned_data.get('cover_upload')
        if not upload: return None
        if upload.size>2*1024*1024: raise forms.ValidationError('Máximo de 2 MB.')
        try:
            with Image.open(upload) as img:
                if img.format not in ('JPEG','PNG','WEBP') or max(img.size)>4096 or getattr(img,'n_frames',1)!=1:
                    raise forms.ValidationError('Imagem estática de até 4096 pixels por lado.')
                img=ImageOps.exif_transpose(img).convert('RGB')
                img.thumbnail((1200,800))
                out=BytesIO(); img.save(out,format='JPEG',quality=85,optimize=True)
                return out.getvalue()
        except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError):
            raise forms.ValidationError('Imagem inválida.')
    def clean(self):
        data=super().clean()
        if data.get('cover_upload') and data.get('clear_cover'): raise forms.ValidationError('Escolha enviar ou remover a capa.')
        return data
    def save(self, commit=True):
        obj=super().save(commit=False)
        if self.cleaned_data.get('clear_cover'): obj.cover=None
        elif self.cleaned_data.get('cover_upload'): obj.cover=self.cleaned_data['cover_upload']
        if commit: obj.save()
        return obj

class LinkForm(forms.Form):
    topic_id=forms.IntegerField(min_value=1, max_value=2**63-1, widget=forms.HiddenInput)
    position=forms.IntegerField(label='Ordem',min_value=0,max_value=2147483647,initial=0)

class EnrollmentForm(forms.Form):
    email=forms.EmailField(label='E-mail de uma conta existente',max_length=254)
    days=forms.IntegerField(label='Dias de acesso (opcional: usa o prazo do curso)', required=False,min_value=1,max_value=3650)
