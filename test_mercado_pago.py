import unittest
import hashlib,hmac,sqlite3
from contextlib import contextmanager
from mercado_pago import payload, credited, valid_url, valid_checkout, enabled, webhook_signature, check_order, MPError
from unittest.mock import patch
class MP(unittest.TestCase):
    def test_payload(self):
        self.assertEqual(payload('x',1501)['total_amount'],'15.01')
        self.assertEqual(payload('x',1501)['items'][0]['unit_price'],'15.01')
    def test_reconcile(self):
        o=dict(id='ORDTST1',external_reference='x',currency='BRL',total_amount='15.01',total_paid_amount='15.01',status='processed',status_detail='accredited')
        self.assertTrue(credited(o,'ORDTST1','x',1501))
        for k,v in [('currency','USD'),('external_reference','y'),('total_paid_amount','15.00'),('status_detail','partially_refunded'),('id','OTHER')]:
            self.assertFalse(credited(dict(o,**{k:v}),'ORDTST1','x',1501))
    def test_production_order_rejected(self):
        o=dict(id='ORD01LIVE',external_reference='x',currency='BRL',total_amount='15.01',total_paid_amount='15.01',status='processed',status_detail='accredited')
        self.assertFalse(credited(o,'ORD01LIVE','x',1501))
    def test_url(self):
        self.assertTrue(valid_url('https://www.mercadopago.com.br/checkout/v1/redirect'))
        self.assertFalse(valid_url('https://www.mercadopago.com.br.evil.test/'))
        self.assertTrue(valid_checkout('https://www.mercadopago.com.br/checkout/v1/redirect?order_id=ORDTST1','ORDTST1'))
        self.assertFalse(valid_checkout('https://www.mercadopago.com.br/checkout/v1/redirect?order_id=ORDLIVE1','ORDTST1'))
    def test_disabled_live(self):
        with patch.dict('os.environ',{'UZAR_MP_TEST':'1','MP_ACCESS_TOKEN':'APP_USR-fake'}):
            self.assertFalse(enabled())
    def test_webhook_signature(self):
        ts='1742505638683'; now=int(ts)/1000
        key='fake-test-webhook-secret-not-real'
        oid='ORDTSTABC123'; req='request-123'
        mac=hmac.new(key.encode(),f'id:{oid.lower()};request-id:{req};ts:{ts};'.encode(),hashlib.sha256).hexdigest()
        signature=f'ts={ts},v1={mac}'
        self.assertTrue(webhook_signature(key,oid,req,signature,now))
        self.assertFalse(webhook_signature(key,oid,'other',signature,now))
        self.assertFalse(webhook_signature(key,'ORDLIVE1',req,signature,now))
        self.assertFalse(webhook_signature(key,oid,req,signature,now+601))
        self.assertFalse(webhook_signature(key,oid,req,signature+',ts='+ts,now))
    def test_persistent_reconciliation(self):
        connection=sqlite3.connect(':memory:')
        connection.execute('CREATE TABLE mp_verification(ride_id INTEGER PRIMARY KEY,state TEXT,provider_status TEXT,checked_at INTEGER)')
        @contextmanager
        def db():
            with connection:yield connection
        row=dict(ride_id=1,order_id='ORDTST1',reference='x',price=1501)
        approved=dict(id='ORDTST1',external_reference='x',currency='BRL',total_amount='15.01',total_paid_amount='15.01',status='processed',status_detail='accredited')
        with patch('mercado_pago.call',return_value=approved):
            self.assertEqual(check_order(db,row),'credited')
            self.assertEqual(check_order(db,row),'credited')
        self.assertEqual(connection.execute('SELECT count(*) FROM mp_verification').fetchone()[0],1)
        with patch('mercado_pago.call',return_value=dict(approved,status='refunded',status_detail='refunded')):
            self.assertEqual(check_order(db,row),'not_credited')
        self.assertEqual(connection.execute('SELECT state FROM mp_verification').fetchone()[0],'not_credited')
        with patch('mercado_pago.call',return_value=dict(approved,total_amount='99.00')):
            with self.assertRaises(MPError):check_order(db,row)
        connection.close()
if __name__=='__main__': unittest.main()
