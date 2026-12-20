import unittest
from mercado_pago import payload, credited, valid_url, enabled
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
    def test_disabled_live(self):
        with patch.dict('os.environ',{'UZAR_MP_TEST':'1','MP_ACCESS_TOKEN':'APP_USR-fake'}):
            self.assertFalse(enabled())
if __name__=='__main__': unittest.main()
