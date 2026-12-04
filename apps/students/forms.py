from django import forms

class SignupForm(forms.Form):
    first_name = forms.CharField(label='Nome',max_length=150)
    email = forms.EmailField(label='E-mail',max_length=254)
