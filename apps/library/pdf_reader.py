"""Private, watermarked PDF rendering. Never return source bytes to clients."""
import math
from contextlib import contextmanager
from io import BytesIO
from threading import Lock

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont

MAX_SOURCE = 20 * 1024 * 1024
MAX_SIDE = 2000
PDFIUM_LOCK = Lock()  # PDFium is not thread-safe, even across documents.

class ReaderError(Exception):
    pass

class ReaderBusy(Exception):
    pass

@contextmanager
def document(field):
    # Hold the lock from opening to closing, including every PDFium call.
    if not PDFIUM_LOCK.acquire(timeout=5):
        raise ReaderBusy
    try:
        with field.open('rb') as source:
            data = source.read(MAX_SOURCE + 1)
        if not data.startswith(b'%PDF-') or len(data) > MAX_SOURCE:
            raise ReaderError('Invalid PDF size or format')
        doc = pdfium.PdfDocument(data)
        try:
            yield doc
        finally:
            doc.close()
    finally:
        PDFIUM_LOCK.release()

def page_count(field):
    with document(field) as doc:
        return len(doc)

def watermark(image, account_id):
    # Only a pseudonymous internal account number, not email or name.
    label = f'QCurso | Conta {account_id} | Uso individual'
    w, h = image.size
    size = max(12, min(30, w // 46))
    font = ImageFont.load_default(size=size)
    overlay = Image.new('RGBA', image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for y in range(max(10, h // 8), h, max(60, h // 4)):
        draw.text((w // 2, y), label, font=font, anchor='mm', fill=(125, 28, 40, 78), stroke_width=0)
    marked = Image.alpha_composite(image.convert('RGBA'), overlay).convert('RGB')
    # Put the stronger footer outside the original page to preserve its content.
    result = Image.new('RGB', (w, h + size*2), 'white')
    result.paste(marked, (0, 0))
    ImageDraw.Draw(result).text((w//2, h+size), label, font=font, anchor='mm', fill=(110,30,40))
    return result

def render_page(field, number, account_id):
    with document(field) as doc:
        if not 1 <= number <= len(doc):
            raise IndexError('Page outside document')
        page = doc[number-1]
        try:
            w, h = page.get_size()
            if not all(math.isfinite(x) and x > 0 for x in (w, h)):
                raise ReaderError('Invalid page geometry')
            scale = min(2.5, MAX_SIDE / max(w,h))
            if min(w,h)*scale < 1:
                raise ReaderError('Invalid page geometry')
            bitmap = page.render(scale=scale, may_draw_forms=False)
            try:
                image = bitmap.to_pil().convert('RGB').copy()
            finally:
                bitmap.close()
        finally:
            page.close()
    # All PDFium objects closed before releasing the lock. No disk cache.
    with BytesIO() as output:
        watermark(image, account_id).save(output, format='JPEG', quality=90, optimize=True)
        return output.getvalue()
