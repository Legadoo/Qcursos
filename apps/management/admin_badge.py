from hashlib import sha256
from io import BytesIO
from pathlib import Path
import os
import tempfile
import warnings

from django.conf import settings
from django.http import FileResponse, HttpResponse
from django.shortcuts import redirect
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST
from apps.management.views import staff_only
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 16_000_000


def photo_path(user):
    # Never use supplied filenames, user IDs from requests, or public MEDIA_ROOT.
    base = Path(os.environ.get('QCURSO_ADMIN_PHOTO_DIR') or
                (Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'QCursoData' / 'AdminPhotos'))
    project = sha256(str(Path(settings.BASE_DIR).resolve()).encode()).hexdigest()[:20]
    identity = sha256(f'{user.pk}:{user.date_joined.isoformat()}'.encode()).hexdigest()
    return base / project / (identity + '.jpg')


def normalize_photo(upload):
    if not upload or upload.size > MAX_BYTES or upload.size == 0:
        raise ValueError('Selecione uma foto de ate 5 MB.')
    data = upload.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError('Foto muito grande.')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as im:
                if im.format not in {'JPEG', 'PNG', 'WEBP'} or getattr(im, 'n_frames', 1) != 1:
                    raise ValueError('Use uma imagem JPG, PNG ou WebP estatica.')
                if im.width * im.height > MAX_PIXELS or max(im.size) > 8000:
                    raise ValueError('Imagem excede o limite de resolucao.')
                im.load()
                image = ImageOps.exif_transpose(im).convert('RGB')
                image.thumbnail((900, 900), Image.Resampling.LANCZOS)
                clean = Image.new('RGB', image.size)
                clean.paste(image)
                result = BytesIO()
                clean.save(result, 'JPEG', quality=88, optimize=True)
                return result.getvalue()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError('Arquivo de imagem invalido.') from exc


@staff_only
@require_GET
def badge_photo(request):
    path = photo_path(request.user)
    try:
        response = FileResponse(path.open('rb'), content_type='image/jpeg')
    except FileNotFoundError:
        # Fixed illustration, never user-provided SVG.
        response = HttpResponse('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><rect width="200" height="200" fill="#30333d"/><circle cx="100" cy="72" r="35" fill="#9296a2"/><path d="M30 190v-12a70 70 0 0 1 140 0v12" fill="#9296a2"/></svg>', content_type='image/svg+xml')
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@staff_only
@require_POST
@csrf_protect
def badge_upload(request):
    try:
        data = normalize_photo(request.FILES.get('photo'))
    except ValueError as exc:
        return HttpResponse(str(exc) + ' Volte para Minha conta e tente novamente.', status=400, content_type='text/plain; charset=utf-8')
    path = photo_path(request.user)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.photo-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as file:
            file.write(data)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    return redirect('account')
