import json
from django import forms
from django.core.exceptions import ValidationError
from .models import Question

LETTERS = 'ABCDEFGHIJ'

class QuestionForm(forms.Form):
    statement = forms.CharField(label='Enunciado', max_length=12000, widget=forms.Textarea(attrs={'rows': 5}))
    position = forms.IntegerField(label='Ordem', min_value=0, max_value=2147483647, initial=0)
    correct = forms.ChoiceField(label='Alternativa correta', choices=[('', 'Selecione')] + [(c,c) for c in LETTERS])
    explanation = forms.CharField(label='Explicação / gabarito comentado', max_length=12000, widget=forms.Textarea(attrs={'rows': 5}))

    def __init__(self, *args, instance, **kwargs):
        self.instance = instance
        initial = kwargs.setdefault('initial', {})
        if instance.pk:
            initial.update(statement=instance.statement, position=instance.position, correct=LETTERS[instance.correct_index], explanation=instance.explanation)
            initial.update({f'alt_{c}': v for c,v in zip(LETTERS, instance.alternatives)})
        super().__init__(*args, **kwargs)
        for i,c in enumerate(LETTERS):
            self.fields[f'alt_{c}'] = forms.CharField(label=f'Alternativa {c}', required=i<2, max_length=4000, widget=forms.Textarea(attrs={'rows': 2}))
        self.order_fields(['statement','position', *[f'alt_{c}' for c in LETTERS], 'correct','explanation'])

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        alternatives = [data[f'alt_{c}'] for c in LETTERS]
        while alternatives and not alternatives[-1]:
            alternatives.pop()
        if not all(alternatives):
            raise forms.ValidationError('Preencha as alternativas em sequência, sem deixar letras vazias no meio.')
        self.instance.statement = data['statement']
        self.instance.position = data['position']
        self.instance.alternatives = alternatives
        self.instance.correct_index = LETTERS.index(data['correct'])
        self.instance.explanation = data['explanation']
        try:
            self.instance.full_clean()
        except ValidationError as exc:
            raise forms.ValidationError(exc.messages)
        return data

    def save(self):
        self.instance.save()
        return self.instance

class ImportForm(forms.Form):
    payload = forms.CharField(label='Cole o JSON das questões', max_length=1000000, widget=forms.Textarea(attrs={'rows': 14, 'spellcheck':'false'}))

    def __init__(self, *args, topic, **kwargs):
        self.topic = topic
        super().__init__(*args, **kwargs)

    def clean_payload(self):
        try:
            data = json.loads(self.cleaned_data['payload'])
        except (ValueError, RecursionError):
            raise forms.ValidationError('JSON inválido.')
        if not isinstance(data, list) or not 1 <= len(data) <= 200:
            raise forms.ValidationError('Envie uma lista com 1 a 200 questões por importação.')
        objects = []
        for i, row in enumerate(data, 1):
            try:
                if not isinstance(row, dict):
                    raise ValueError('Cada questão deve ser um objeto JSON.')
                statement, alternatives, correct, explanation = (row[k] for k in ('enunciado','alternativas','gabarito','explicacao'))
                position = row.get('ordem', i*10)
                if not isinstance(statement,str) or not isinstance(explanation,str) or not isinstance(alternatives,list) or any(not isinstance(a,str) for a in alternatives):
                    raise ValueError('Enunciado, alternativas e explicação devem ser textos.')
                if not isinstance(correct,str) or len(correct.strip()) != 1 or correct.strip().upper() not in LETTERS:
                    raise ValueError('Gabarito deve ser uma letra de A a J.')
                if type(position) is not int or not 0 <= position <= 2147483647:
                    raise ValueError('Ordem deve ser um inteiro não negativo válido.')
                obj = Question(topic=self.topic, statement=statement.strip(), alternatives=[a.strip() for a in alternatives], correct_index=LETTERS.index(correct.strip().upper()), explanation=explanation.strip(), position=position)
                obj.full_clean()
            except (KeyError, TypeError, ValueError, ValidationError) as exc:
                raise forms.ValidationError(f'Questão {i}: {exc}')
            objects.append(obj)
        return objects
