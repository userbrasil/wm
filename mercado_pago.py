"""Checkout Pro Orders adapter. Test-only until deployment and settlement validation."""
import json
import os
import urllib.request
from decimal import Decimal, InvalidOperation
from urllib.parse import quote, urlsplit
from uuid import uuid4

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

def matches(order, order_id, ref, cents):
    try:
        return (str(order_id).startswith('ORDTST') and order['id']==order_id and order['external_reference']==ref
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

def install(app, db, principal, request, jsonify, abort):
    with db() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS mp_orders(
          ride_id INTEGER PRIMARY KEY, reference TEXT UNIQUE NOT NULL,
          idempotency TEXT UNIQUE NOT NULL, order_id TEXT UNIQUE, checkout_url TEXT)''')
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
            return jsonify(checkout_url=p['checkout_url'],test=True)
        try:
            data=call('POST',body=payload(p['reference'],r['price']),key=p['idempotency'])
            oid=data.get('id')
            url=data.get('checkout_url')
            if not oid or not valid_url(url) or not matches(data,oid,p['reference'],r['price']):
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
            order=call('GET',order_id=r['order_id'])
            if not matches(order,r['order_id'],r['reference'],r['price']): raise MPError('Order incompatível')
            return jsonify(status='credited' if credited(order,r['order_id'],r['reference'],r['price']) else 'not_credited',test=True)
        except MPError: return jsonify(error='Falha na consulta'),503
