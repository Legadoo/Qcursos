"""Local integration checks. Rolls back database rows and isolates uploaded files."""
import tempfile
import uuid
from io import BytesIO
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import Client, override_settings
from django.urls import reverse
from pypdf import PdfWriter
from .models import Subject, Topic, Video, PDF


def run():
    suffix = uuid.uuid4().hex
    User = get_user_model()
    with tempfile.TemporaryDirectory(prefix='qcurso_library_test_') as media, override_settings(MEDIA_ROOT=media, ALLOWED_HOSTS=['localhost']), transaction.atomic():
        normal = User.objects.create_user(email=f'normal-{suffix}@example.invalid')
        staff = User.objects.create_user(email=f'staff-{suffix}@example.invalid', is_staff=True)
        admin = User.objects.create_superuser(email=f'admin-{suffix}@example.invalid', password=uuid.uuid4().hex)
        client = Client(HTTP_HOST='localhost')
        root = reverse('library:index')
        assert client.get(root).status_code == 302
        for user in (normal, staff):
            client.force_login(user)
            assert client.get(root).status_code == 403
        staff.user_permissions.add(Permission.objects.get(content_type__app_label='library', codename='manage_library'))
        client.force_login(staff)
        assert client.get(root).status_code == 200
        client.force_login(admin)
        for path in ('/', '/gestao/', '/gestao/usuarios/', '/gestao/identidade/', '/admin/', root):
            assert client.get(path).status_code == 200, path
        print('OK - rotas anteriores, login e permissoes da biblioteca.')
        create_subject = reverse('library:subject_create')
        name = 'Portugues teste ' + suffix
        assert client.post(create_subject, {'name':name, 'description':''}).status_code == 302
        subject = Subject.objects.get(name=name)
        assert client.post(create_subject, {'name':name.upper(), 'description':''}).status_code == 200
        other = Subject.objects.create(name='Legislacao teste '+suffix)
        create_topic = reverse('library:topic_create')
        data = {'subject':subject.pk, 'parent':'', 'title':'Sintaxe '+suffix, 'description':'Teste temporario', 'position':10}
        assert client.post(create_topic, data).status_code == 302
        topic = Topic.objects.get(title=data['title'])
        status = reverse('library:status', args=[topic.pk])
        detail = reverse('library:topic', args=[topic.pk])
        assert topic.status == 'draft'
        assert client.get(status).status_code == 405
        assert client.post(status, {'action':'publish'}).status_code == 302
        topic.refresh_from_db()
        assert topic.status == 'draft'
        assert client.post(create_topic, {**data, 'title':'Filho invalido '+suffix, 'subject':other.pk, 'parent':topic.pk}).status_code == 200
        assert client.post(create_topic, {**data, 'title':'Objeto direto '+suffix, 'parent':topic.pk}).status_code == 302
        child = Topic.objects.get(parent=topic)
        assert child.subject_id == subject.pk
        assert client.post(create_topic, {**data, 'title':'Nivel invalido '+suffix, 'parent':child.pk}).status_code == 200
        print('OK - disciplinas, rascunho vazio, subassuntos e bloqueio de publicacao vazia.')
        video_create = reverse('library:resource_create', args=[topic.pk, 'video'])
        video_data = {'title':'Aula 1', 'url':'https://example.invalid/video', 'position':20}
        assert client.post(video_create, {**video_data, 'url':'http://example.invalid/video'}).status_code == 200
        assert not topic.videos.exists()
        assert client.post(video_create, video_data).status_code == 302
        assert client.post(video_create, {**video_data,'title':'Aula 2','position':10}).status_code == 302
        assert list(topic.videos.values_list('title',flat=True)) == ['Aula 2','Aula 1']
        assert client.post(status, {'action':'publish'}).status_code == 302
        topic.refresh_from_db()
        assert topic.status == 'published'
        assert client.get(detail).status_code == 200
        assert client.post(video_create, video_data).status_code == 403
        assert client.post(reverse('library:resource_delete', args=[topic.pk,'video',topic.videos.first().pk])).status_code == 403
        assert client.post(status, {'action':'draft'}).status_code == 302
        child.refresh_from_db()
        assert child.status == 'draft'
        print('OK - multiplos videos, ordenacao, publicacao sem PDF e retorno ao rascunho.')
        pdf_create = reverse('library:resource_create', args=[child.pk,'pdf'])
        def pdf_upload():
            buf = BytesIO()
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.write(buf)
            return SimpleUploadedFile('material.pdf', buf.getvalue(), content_type='application/pdf')
        bad = {'title':'Invalido','position':1,'file':SimpleUploadedFile('bad.pdf',b'not a pdf',content_type='application/pdf')}
        assert client.post(pdf_create, bad).status_code == 200
        assert not child.pdfs.exists()
        for title in ('Teoria','Revisao'):
            assert client.post(pdf_create, {'title':title,'position':1,'file':pdf_upload()}).status_code == 302
        assert child.pdfs.count() == 2
        pdf = child.pdfs.first()
        pdf_edit = reverse('library:resource_edit', args=[child.pk,'pdf',pdf.pk])
        assert client.post(pdf_edit, {'title':'Material revisado','position':3}).status_code == 302
        pdf.refresh_from_db()
        assert pdf.title == 'Material revisado'
        download = reverse('library:pdf_download', args=[child.pk,pdf.pk])
        response = client.get(download)
        assert response.status_code == 200
        assert response.headers['Content-Type'].startswith('text/html')
        assert b'%PDF-' not in response.content
        assert 'no-store' in response.headers['Cache-Control']
        assert 'attachment' not in response.headers.get('Content-Disposition', '')
        page_url = reverse('library:pdf_page', args=[child.pk,pdf.pk,1])
        assert page_url.encode() in response.content
        image = client.get(page_url)
        assert image.status_code == 200 and image.headers['Content-Type'] == 'image/jpeg'
        assert image.content.startswith(b'\xff\xd8') and 'no-store' in image.headers['Cache-Control']
        assert 'attachment' not in image.headers.get('Content-Disposition', '')
        from PIL import Image
        with Image.open(BytesIO(image.content)) as rendered:
            rendered.verify()
        assert client.get(reverse('library:pdf_page', args=[child.pk,pdf.pk,0])).status_code == 404
        assert client.get(reverse('library:pdf_page', args=[child.pk,pdf.pk,2])).status_code == 404
        assert client.get(reverse('library:pdf_page', args=[topic.pk,pdf.pk,1])).status_code == 404
        assert client.get(download, {'pagina':'2'}).status_code == 404
        assert client.get('/media/' + pdf.file.name).status_code == 404
        assert client.get('/private_media/' + pdf.file.name).status_code == 404
        client.force_login(staff)
        second = client.get(page_url)
        assert second.status_code == 200 and second.content != image.content
        client.force_login(admin)
        assert client.get(reverse('library:pdf_download', args=[topic.pk,pdf.pk])).status_code == 404
        assert client.post(reverse('library:status', args=[child.pk]), {'action':'publish'}).status_code == 302
        child.refresh_from_db()
        assert child.status == 'published'
        client.force_login(normal)
        assert client.get(download).status_code == 403
        assert client.get(page_url).status_code == 403
        client.logout()
        assert client.get(download).status_code == 302
        assert client.get(page_url).status_code == 302
        print('OK - upload multiplo, PDF invalido rejeitado, publicacao apenas com PDF e arquivo protegido.')
        client.force_login(admin)
        secure = Client(HTTP_HOST='localhost', enforce_csrf_checks=True)
        secure.force_login(admin)
        assert secure.post(status, {'action':'publish'}).status_code == 403
        client.force_login(admin)
        assert client.get(root, {'q':suffix,'status':'published'}).status_code == 200
        assert client.get(reverse('library:subjects')).status_code == 200
        assert client.get(reverse('library:topic_edit',args=[topic.pk])).status_code == 200
        print('OK - CSRF, pesquisa, filtros e editor.')
        transaction.set_rollback(True)
    print('OK - registros de teste revertidos e arquivos temporarios removidos.')
