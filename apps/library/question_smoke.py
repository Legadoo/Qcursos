import json
import uuid
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import transaction
from django.test import Client, override_settings
from django.urls import reverse
from .models import Subject, Topic, Question


def run():
    suffix = uuid.uuid4().hex
    User = get_user_model()
    with override_settings(ALLOWED_HOSTS=['localhost']), transaction.atomic():
        admin = User.objects.create_superuser(email=f'questions-admin-{suffix}@example.invalid',password=suffix)
        normal = User.objects.create_user(email=f'questions-normal-{suffix}@example.invalid')
        staff = User.objects.create_user(email=f'questions-staff-{suffix}@example.invalid',is_staff=True)
        subject = Subject.objects.create(name=f'Questões {suffix}')
        topic = Topic.objects.create(subject=subject,title='Assunto de teste')
        other = Topic.objects.create(subject=subject,title='Outro assunto')
        route = lambda name,*args: reverse('library:'+name,args=args)
        c = Client(HTTP_HOST='localhost')
        listing = route('questions',topic.pk)
        creation = route('question_create',topic.pk)
        status = route('status',topic.pk)
        assert c.get(listing).status_code==302
        for user in (normal,staff):
            c.force_login(user)
            assert c.get(listing).status_code==403
        staff.user_permissions.add(Permission.objects.get(content_type__app_label='library',codename='manage_library'))
        c.force_login(staff)
        assert c.get(listing).status_code==200
        c.force_login(admin)
        assert c.get(creation).status_code==200
        c.post(status,{'action':'publish'})
        topic.refresh_from_db()
        assert topic.status=='draft'
        data={'statement':'Pergunta teste', 'position':20,'alt_A':'Opção um','alt_B':'Opção dois','alt_C':'Opção três','alt_D':'Opção quatro','correct':'B','explanation':'EXPLICACAO_PRIVADA_'+suffix}
        for invalid in ({'correct':'J'},{'explanation':''},{'alt_B':''},{'alt_B':'Opção um'},{'alt_C':'','alt_D':'Opção quatro'}):
            assert c.post(creation,{**data,**invalid}).status_code==200
            assert not topic.questions.exists()
        assert c.post(creation,data).status_code==302
        q=topic.questions.get()
        assert q.correct_index==1 and len(q.alternatives)==4
        assert c.post(creation,{**data,'statement':'Outra pergunta','position':10,'alt_D':'','correct':'C'}).status_code==302
        first=topic.questions.first()
        assert first.pk!=q.pk
        assert c.get(route('topic',topic.pk)).status_code==200
        assert c.get(route('index')).status_code==200
        assert c.get(listing,{'q':'Pergunta'}).status_code==200
        assert c.get(route('question_edit',topic.pk,q.pk)).status_code==200
        assert c.post(route('question_edit',topic.pk,q.pk),{**data,'alt_E':'Opção cinco'}).status_code==302
        q.refresh_from_db()
        assert len(q.alternatives)==5
        assert c.get(route('question_edit',other.pk,q.pk)).status_code==404
        assert c.get(route('question_delete',topic.pk,q.pk)).status_code==405
        print('OK - cadastro, edição, alternativas, validação, ordenação, permissões.')
        batch=route('question_import',topic.pk)
        row={'enunciado':'Importada','alternativas':['A1','B1'],'gabarito':'A','explicacao':'Explicação','ordem':30}
        assert c.get(batch).status_code==200
        assert c.post(batch,{'payload':json.dumps([row,{**row,'gabarito':'J'}])}).status_code==200
        assert topic.questions.count()==2
        assert c.post(batch,{'payload':json.dumps([row,{**row,'enunciado':'Importada 2','ordem':40}])}).status_code==302
        assert topic.questions.count()==4
        imported=topic.questions.last()
        assert c.post(route('question_delete',topic.pk,imported.pk)).status_code==302
        assert topic.questions.count()==3
        print('OK - importação atômica e remoção em rascunho.')
        preview=route('question_preview',topic.pk,q.pk)
        r=c.get(preview)
        assert r.status_code==200 and data['explanation'].encode() not in r.content
        assert b'Gabarito:' not in r.content
        assert c.post(preview,{'answer':'J'}).status_code==400
        r=c.post(preview,{'answer':'A'})
        assert r.status_code==200 and 'Você errou.'.encode() in r.content and data['explanation'].encode() in r.content
        r=c.post(preview,{'answer':'B'})
        assert r.status_code==200 and 'Você acertou!'.encode() in r.content
        assert c.get(route('question_preview',other.pk,q.pk)).status_code==404
        assert c.post(status,{'action':'publish'}).status_code==302
        topic.refresh_from_db()
        assert topic.status=='published' and not topic.videos.exists() and not topic.pdfs.exists()
        assert c.post(creation,data).status_code==403
        assert c.post(batch,{'payload':json.dumps([row])}).status_code==403
        assert c.post(route('question_delete',topic.pk,q.pk)).status_code==403
        assert c.post(route('question_edit',topic.pk,q.pk),data).status_code==403
        secure=Client(HTTP_HOST='localhost',enforce_csrf_checks=True)
        secure.force_login(admin)
        assert secure.post(preview,{'answer':'B'}).status_code==403
        c.force_login(normal)
        assert c.get(preview).status_code==403
        assert c.post(preview,{'answer':'B'}).status_code==403
        c.force_login(admin)
        assert c.post(status,{'action':'draft'}).status_code==302
        for item in list(topic.questions.all()):
            assert c.post(route('question_delete',topic.pk,item.pk)).status_code==302
        assert c.post(status,{'action':'publish'}).status_code==302
        topic.refresh_from_db()
        assert topic.status=='draft'
        print('OK - feedback imediato, gabarito protegido, publicação só com questões, CSRF e isolamento.')
        transaction.set_rollback(True)
    print('OK - registros temporários revertidos.')
