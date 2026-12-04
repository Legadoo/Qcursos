"""Transport for QCurso plain-text, single-recipient account messages."""
import json
from email.utils import parseaddr
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
from django.core.validators import validate_email


class BrevoDeliveryError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def deliver(message):
    name, sender = parseaddr(settings.DEFAULT_FROM_EMAIL)
    _, actual = parseaddr(message.from_email)
    if actual != sender or len(message.to) != 1 or message.cc or message.bcc or message.attachments or getattr(message, 'alternatives', None) or message.content_subtype != 'plain':
        raise BrevoDeliveryError('Only configured sender and one plain-text recipient are supported.')
    recipient_name, recipient = parseaddr(message.to[0])
    validate_email(sender)
    validate_email(recipient)
    payload = {'sender': {'name': name or 'QCurso', 'email': sender},
               'to': [{'email': recipient}], 'subject': message.subject,
               'textContent': message.body}
    request = Request('https://api.brevo.com/v3/smtp/email',
                      data=json.dumps(payload).encode('utf-8'),
                      headers={'api-key': settings.ACCOUNT_BREVO_API_KEY,
                               'Content-Type': 'application/json', 'Accept': 'application/json'},
                      method='POST')
    try:
        with build_opener(NoRedirect()).open(request, timeout=settings.EMAIL_TIMEOUT or 10) as response:
            if response.status != 201:
                raise BrevoDeliveryError('Unexpected HTTP status: %s' % response.status)
            result = json.loads(response.read(65536))
            if not isinstance(result, dict) or not result.get('messageId'):
                raise BrevoDeliveryError('Missing provider message ID.')
    except HTTPError as exc:
        raise BrevoDeliveryError('Brevo HTTP %s' % exc.code) from None
    except (URLError, OSError, ValueError) as exc:
        raise BrevoDeliveryError('Brevo transport: ' + type(exc).__name__) from None


class EmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        count = 0
        for message in email_messages or ():
            try:
                deliver(message)
                count += 1
            except Exception:
                if not self.fail_silently:
                    raise
        return count
