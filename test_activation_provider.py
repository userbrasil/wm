"""No real email is sent in these tests."""
import json
import os
import unittest
from unittest.mock import patch, MagicMock
import activation

class ProviderTests(unittest.TestCase):
    def test_unconfigured(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertFalse(activation.configured())
    def test_https_delivery(self):
        with patch.dict(os.environ,{'UZAR_BREVO_API_KEY':'fake','UZAR_EMAIL_FROM':'sender@example.invalid','UZAR_OTP_SECRET':'x'*40},clear=True):
            self.assertEqual(activation.provider(),'brevo')
            with patch('activation.urlopen') as http:
                response=http.return_value.__enter__.return_value
                response.status=201
                response.read.return_value=b'{"messageId":"mock"}'
                activation.send('receiver@example.invalid','register','012345')
                req=http.call_args.args[0]
                self.assertEqual(req.full_url,'https://api.brevo.com/v3/smtp/email')
                self.assertEqual(req.get_header('Api-key'),'fake')
                payload=json.loads(req.data)
                self.assertEqual(payload['to'],[{'email':'receiver@example.invalid'}])
                self.assertIn('012345',payload['textContent'])
                response.read.return_value=b'{}'
                with self.assertRaises(OSError): activation.send('receiver@example.invalid','recover','123456')
    def test_requires_secret(self):
        with patch.dict(os.environ,{'UZAR_BREVO_API_KEY':'fake','UZAR_EMAIL_FROM':'sender@example.invalid'},clear=True):
            self.assertFalse(activation.configured())

if __name__=='__main__': unittest.main()
