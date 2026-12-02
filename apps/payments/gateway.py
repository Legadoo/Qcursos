import hashlib
import hmac
import json
import os
import re
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import URLError
from urllib.parse import urlsplit
from decimal import Decimal
from dataclasses import dataclass

class GatewayError(Exception): pass

@dataclass(frozen=True)
class Config:
    token: str
    secret: str
    collector: str
    base: str
    live: bool

    @classmethod
    def load(cls):
        mode=os.getenv('MP_MODE','disabled')
        if mode not in ('test','live'): raise GatewayError('Pagamentos ainda não configurados.')
        token=os.getenv('MP_ACCESS_TOKEN','').strip()
        secret=os.getenv('MP_WEBHOOK_SECRET','').strip()
        collector=os.getenv('MP_COLLECTOR_ID','').strip()
        base=os.getenv('MP_PUBLIC_BASE_URL','').strip().rstrip('/')
        parsed=urlsplit(base)
        if not token or not secret or not re.fullmatch(r'[0-9]{1,40}',collector) or parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
            raise GatewayError('Configuração incompleta do Mercado Pago.')
        from django.conf import settings
        if mode=='live' and (os.getenv('MP_ALLOW_LIVE')!='1' or settings.DEBUG): raise GatewayError('Modo produção bloqueado.')
        return cls(token,secret,collector,base,mode=='live')

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def api(config, path, payload=None):
    request=Request('https://api.mercadopago.com'+path,
        data=json.dumps(payload,ensure_ascii=False).encode('utf-8') if payload is not None else None,
        headers={'Authorization':'Bearer '+config.token,'Content-Type':'application/json','Accept':'application/json'},
        method='POST' if payload is not None else 'GET')
    try:
        with build_opener(NoRedirect()).open(request,timeout=8) as response:
            data=response.read(1024*1024+1)
            if len(data)>1024*1024: raise GatewayError('Resposta excessiva do gateway.')
            obj=json.loads(data,parse_float=Decimal)
            if not isinstance(obj,dict): raise GatewayError('Resposta inválida do gateway.')
            return obj
    except (URLError, OSError, ValueError) as exc:
        raise GatewayError('Não foi possível consultar o Mercado Pago.') from exc

def preference(config,order):
    back=config.base+'/compras/'+str(order.reference)+'/'
    payload={'items':[{'id':str(order.course_id),'title':order.title,'quantity':1,'currency_id':'BRL','unit_price':float(order.amount)}],
        'external_reference':str(order.reference), 'notification_url':config.base+'/pagamentos/webhook/?source_news=webhooks',
        'back_urls':dict(success=back,pending=back,failure=back), 'auto_return':'approved',
        'payment_methods':{'excluded_payment_types':[{'id':'ticket'}]}}
    data=api(config,'/checkout/preferences',payload)
    url=data.get('init_point','')
    parsed=urlsplit(url)
    host=parsed.hostname or ''
    if parsed.scheme!='https' or parsed.username or parsed.password or not (host=='mercadopago.com.br' or host.endswith('.mercadopago.com.br') or host=='mercadopago.com' or host.endswith('.mercadopago.com')) or not data.get('id'):
        raise GatewayError('Checkout não retornou endereço válido.')
    return str(data['id']),url

def payment(config,pid):
    if not re.fullmatch(r'[0-9]{1,40}',str(pid)): raise GatewayError('Identificador inválido.')
    return api(config,'/v1/payments/'+str(pid))

def valid_signature(secret,pid,request_id,signature):
    if not re.fullmatch(r'[0-9]{1,40}',pid or '') or not request_id or not signature or len(signature)>512: return False
    try:
        parts=dict(part.strip().split('=',1) for part in signature.split(','))
        ts=parts['ts']; digest=parts['v1']
        if not re.fullmatch(r'\d{9,16}',ts) or not re.fullmatch(r'[0-9a-fA-F]{64}',digest): return False
        manifest=f'id:{pid};request-id:{request_id};ts:{ts};'
        expected=hmac.new(secret.encode(),manifest.encode(),hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected,digest.lower())
    except (ValueError,KeyError): return False
