"""Checkout Pro Orders adapter. Test-only until deployment and settlement validation."""
import json
import hashlib
import hmac
import re
import time
import os
import urllib.request
from decimal import Decimal, InvalidOperation
from urllib.parse import quote, urlsplit, parse_qs
from uuid import uuid4
from miniweb import session
from finance import split

API = 'https://api.mercadopago.com/v1/orders'
class MPError(Exception):
    pass

def enabled():
    # O Checkout Pro Orders usa APP_USR inclusive em Teste, por isso
    # exige variável exclusiva e confirma ORDTST antes de liberar o link.
    return (os.getenv('UZAR_MP_TEST') == '1'
            and os.getenv('MP_TEST_ACCESS_TOKEN','').startswith(('APP_USR-','TEST-'))
            and bool(os.getenv('MP_TEST_BUYER_EMAIL')))

def amount(cents):
    if type(cents) is not int or cents <= 0:
        raise ValueError('Invalid amount')
    return f'{Decimal(cents)/100:.2f}'

def payload(reference, cents):
    price = amount(cents)
    return dict(type='online', processing_mode='manual', total_amount=price,
                external_reference=reference,
                payer={'email':os.getenv('MP_TEST_BUYER_EMAIL','')},
                items=[dict(title='Corrida UZAR', quantity=1, unit_price=price)])

def call(method, order_id=None, body=None, key=None):
    if not enabled():
        raise MPError('Checkout de teste indisponível')
    url = API + ('/' + quote(order_id, safe='') if order_id else '')
    headers={'Authorization':'Bearer '+os.environ['MP_TEST_ACCESS_TOKEN'],
             'Accept':'application/json','Content-Type':'application/json'}
    if key:
        headers['X-Idempotency-Key']=key
    req=urllib.request.Request(url,method=method,headers=headers,
        data=json.dumps(body).encode() if body else None)
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            result=json.load(response)
        if not isinstance(result,dict):
            raise MPError('Resposta inválida')
        return result
    except (OSError, ValueError) as e:
        raise MPError('Falha na consulta ao Mercado Pago') from e

def valid_url(url):
    try:
        p=urlsplit(url)
        return p.scheme=='https' and p.hostname=='www.mercadopago.com.br' and p.port in (None,443) and not p.username and not p.password and p.path.startswith('/checkout/')
    except (ValueError, TypeError):
        return False

def valid_checkout(url,order_id):
    return (bool(re.fullmatch(r'ORDTST[A-Z0-9]{1,80}',order_id or '')) and valid_url(url)
            and parse_qs(urlsplit(url).query).get('order_id')==[order_id])

def matches(order, order_id, ref, cents):
    try:
        return (bool(re.fullmatch(r'ORDTST[A-Z0-9]{1,80}',str(order_id))) and order['id']==order_id and order['external_reference']==ref
                and order['currency']=='BRL' and Decimal(order['total_amount'])==Decimal(amount(cents)))
    except (KeyError, TypeError, InvalidOperation, ValueError):
        return False

def credited(order, order_id, ref, cents):
    try:
        return (matches(order, order_id, ref, cents)
                and order['status']=='processed' and order['status_detail']=='accredited'
                and Decimal(order['total_paid_amount'])==Decimal(amount(cents)))
    except (KeyError, TypeError, InvalidOperation, ValueError):
        return False

def webhook_signature(secret, order_id, request_id, signature, now=None):
    """Validate signed test notification; never trust its body as payment evidence."""
    if not secret or len(secret)<16 or not re.fullmatch(r'ORDTST[A-Z0-9]{1,80}',order_id or ''):
        return False
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',request_id or ''):
        return False
    try:
        fields={}
        for part in signature.split(','):
            k,v=part.strip().split('=',1)
            if k in fields:return False
            fields[k]=v
        ts=fields['ts']; received=fields['v1']
        if not re.fullmatch(r'[0-9]{10,13}',ts) or not re.fullmatch(r'[0-9a-fA-F]{64}',received):
            return False
        moment=int(ts)/(1000 if len(ts)==13 else 1)
        if abs((time.time() if now is None else now)-moment)>600:return False
        message=f'id:{order_id.lower()};request-id:{request_id};ts:{ts};'
        expected=hmac.new(secret.encode(),message.encode(),hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected,received.lower())
    except (AttributeError,KeyError,ValueError):
        return False

def check_order(db,row):
    if not re.fullmatch(r'ORDTST[A-Z0-9]{1,80}',row['order_id'] or ''):raise MPError('Order não é de teste')
    order=call('GET',order_id=row['order_id'])
    if not matches(order,row['order_id'],row['reference'],row['price']):
        raise MPError('Order incompatível')
    state='credited' if credited(order,row['order_id'],row['reference'],row['price']) else 'not_credited'
    # Keep only allowlisted status values: no provider payload, credentials or personal data.
    detail=order.get('status','')
    if detail not in ('created','processing','processed','canceled','cancelled','expired','failed','refunded','charged_back','action_required'):
        detail='other'
    with db() as c:
        c.execute("""INSERT INTO mp_verification(ride_id,state,provider_status,checked_at)
            VALUES (?,?,?,?) ON CONFLICT(ride_id) DO UPDATE SET state=excluded.state,
            provider_status=excluded.provider_status,checked_at=excluded.checked_at""",
            (row['ride_id'],state,detail,int(time.time())))
    return state

def install(app, db, principal, request, jsonify, abort):
    with db() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS mp_orders(
          ride_id INTEGER PRIMARY KEY, reference TEXT UNIQUE NOT NULL,
          idempotency TEXT UNIQUE NOT NULL, order_id TEXT UNIQUE, checkout_url TEXT)''')
        c.execute('CREATE TABLE IF NOT EXISTS mp_verification(ride_id INTEGER PRIMARY KEY,state TEXT NOT NULL,provider_status TEXT NOT NULL,checked_at INTEGER NOT NULL)')
    @app.get('/payments/availability')
    def availability():
        return jsonify(test_enabled=enabled(), real_enabled=False)
    @app.post('/checkout/<int:i>')
    def checkout(i):
        u=principal()
        with db() as c:
            r=c.execute("SELECT * FROM rides WHERE id=? AND passenger=? AND method='online'",(i,u['id'])).fetchone()
            if not r: abort(404)
            if not enabled(): return jsonify(error='Mercado Pago de teste não configurado'),503
            if r['status']!='finished': abort(409)
            c.execute('INSERT OR IGNORE INTO mp_orders(ride_id,reference,idempotency) VALUES(?,?,?)',
                      (i,'uzar-'+uuid4().hex,uuid4().hex))
            p=c.execute('SELECT * FROM mp_orders WHERE ride_id=?',(i,)).fetchone()
        if p['order_id']:
            if not valid_checkout(p['checkout_url'],p['order_id']): abort(409)
            return jsonify(checkout_url=p['checkout_url'],test=True)
        try:
            data=call('POST',body=payload(p['reference'],r['price']),key=p['idempotency'])
            oid=data.get('id')
            url=data.get('checkout_url')
            if not oid or not valid_checkout(url,oid) or not matches(data,oid,p['reference'],r['price']):
                raise MPError('Order incompatível')
            with db() as c:
                c.execute('UPDATE mp_orders SET order_id=?, checkout_url=? WHERE ride_id=? AND order_id IS NULL',(oid,url,i))
                p=c.execute('SELECT * FROM mp_orders WHERE ride_id=?',(i,)).fetchone()
            return jsonify(checkout_url=p['checkout_url'],test=True)
        except MPError:
            return jsonify(error='Erro no Mercado Pago de teste'),503
    @app.get('/checkout/<int:i>/status')
    def status(i):
        u=principal()
        with db() as c:
            r=c.execute("SELECT r.price,p.* FROM rides r JOIN mp_orders p ON p.ride_id=r.id WHERE r.id=? AND r.passenger=?",(i,u['id'])).fetchone()
        if not r: abort(404)
        if not enabled(): abort(503)
        if not r['order_id']: return jsonify(status='pending',test=True)
        try:
            return jsonify(status=check_order(db,r),test=True)
        except MPError: return jsonify(error='Falha na consulta'),503

    @app.post('/payments/webhook')
    def webhook():
        # Configure only the Test URL at the provider. Until enabled this endpoint is inert.
        secret=os.getenv('MP_TEST_WEBHOOK_SECRET','')
        if not enabled() or not secret: abort(503)
        oid=request.args.get('data.id','')
        if not webhook_signature(secret,oid,request.headers.get('X-Request-Id',''),request.headers.get('X-Signature','')):
            abort(401)
        with db() as c:
            row=c.execute("""SELECT p.*,r.price FROM mp_orders p JOIN rides r ON r.id=p.ride_id
                             WHERE p.order_id=? AND r.status='finished' AND r.method='online'""",(oid,)).fetchone()
        if not row:return jsonify(ok=True,ignored=True)
        try:
            check_order(db,row)
        except MPError:
            return jsonify(error='Consulta temporariamente indisponível'),503
        return jsonify(ok=True,test=True)

    def admin_only():
        if session.get('admin') is not True: abort(401)

    @app.get('/admin/finance')
    def admin_finance():
        admin_only()
        with db() as c:
            rows=c.execute("""SELECT p.ride_id,r.price,p.order_id,v.state,v.provider_status,v.checked_at
                              FROM mp_orders p JOIN rides r ON r.id=p.ride_id
                              LEFT JOIN mp_verification v ON v.ride_id=p.ride_id
                              ORDER BY p.ride_id DESC LIMIT 100""").fetchall()
        return jsonify(entries=[dict(row) for row in rows if not row['order_id'] or row['order_id'].startswith('ORDTST')],
                       test_enabled=enabled(),webhook_configured=bool(os.getenv('MP_TEST_WEBHOOK_SECRET')),real_enabled=False)

    @app.post('/admin/finance/simulate')
    def admin_simulate():
        admin_only()
        try:
            raw_amount=request.form.get('amount','').replace(',','.')
            raw_rate=request.form.get('rate','').replace(',','.')
            if not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,2})?',raw_amount) or not re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,2})?',raw_rate):abort(400)
            cents=int(Decimal(raw_amount)*100)
            bps=int(Decimal(raw_rate)*100)
            if cents<=0:abort(400)
            result=split(cents,bps)
        except (ValueError,InvalidOperation):abort(400)
        return jsonify(**result,simulation=True,transferred=False)
