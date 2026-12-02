from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError

class SignupForm(forms.Form):
    first_name = forms.CharField(label='Nome',max_length=150)
    email = forms.EmailField(label='E-mail',max_length=254)
    password1 = forms.CharField(label='Senha',max_length=128,strip=False,widget=forms.PasswordInput(attrs={'autocomplete':'new-password'}),help_text=password_validation.password_validators_help_text_html())
    password2 = forms.CharField(label='Confirme a senha',max_length=128,strip=False,widget=forms.PasswordInput(attrs={'autocomplete':'new-password'}))
    def clean(self):
        data=super().clean()
        a,b=data.get('password1'),data.get('password2')
        if a and b and a!=b: self.add_error('password2','As senhas não coincidem.')
        if a:
            user=get_user_model()(email=data.get('email','').strip().lower(),first_name=data.get('first_name',''))
            try: password_validation.validate_password(a,user)
            except ValidationError as exc: self.add_error('password1',exc)
        return data
