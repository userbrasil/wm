import unittest
from finance import reconcile,split
class Finance(unittest.TestCase):
 def test_reconciliation(self):
  p=dict(id=123,external_reference='ride-1',transaction_amount='15.00',currency_id='BRL',status='approved')
  self.assertTrue(reconcile(p,'ride-1',1500))
  for k,v in [('status','pending'),('transaction_amount','14.99'),('currency_id','USD'),('external_reference','ride-2'),('id',None)]:
   self.assertFalse(reconcile(dict(p,**{k:v}),'ride-1',1500))
  self.assertFalse(reconcile({},'ride-1',1500))
 def test_split(self):
  self.assertEqual(split(1500,2000),dict(gross=1500,commission=300,driver=1200))
  self.assertEqual(split(101,3333)['driver']+split(101,3333)['commission'],101)
  with self.assertRaises(ValueError):split(100,10001)
if __name__=='__main__':unittest.main()
