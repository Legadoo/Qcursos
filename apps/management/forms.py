from io import BytesIO
from django import forms
from PIL import Image, ImageOps, UnidentifiedImageError
from .models import Branding

class BrandingForm(forms.ModelForm):
    logo_upload = forms.FileField(label='Novo logotipo (PNG, JPEG ou WebP)', required=False,
        widget=forms.ClearableFileInput(attrs={'accept': 'image/png,image/jpeg,image/webp'}))
    clear_logo = forms.BooleanField(label='Restaurar logotipo padrão', required=False)

    class Meta:
        model = Branding
        fields = ('name', 'headline', 'tagline', 'primary_color')
        widgets = {'tagline': forms.Textarea(attrs={'rows': 3})}

    def clean_logo_upload(self):
        upload = self.cleaned_data.get('logo_upload')
        if not upload:
            return None
        if upload.size > 2 * 1024 * 1024:
            raise forms.ValidationError('O arquivo deve ter no máximo 2 MB.')
        try:
            with Image.open(upload) as im:
                if im.format not in ('PNG', 'JPEG', 'WEBP') or max(im.size) > 2048 or getattr(im, 'n_frames', 1) != 1:
                    raise forms.ValidationError('Use uma imagem estática de até 2048 × 2048 pixels.')
                im = ImageOps.exif_transpose(im).convert('RGBA')
                im.thumbnail((512, 512))
                out = BytesIO()
                im.save(out, format='PNG', optimize=True)
                return out.getvalue()
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            raise forms.ValidationError('Arquivo de imagem inválido.')

    def clean(self):
        data = super().clean()
        if data.get('logo_upload') and data.get('clear_logo'):
            raise forms.ValidationError('Escolha enviar uma nova imagem ou restaurar a padrão, não ambos.')
        return data
