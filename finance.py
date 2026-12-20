"""Local payment reconciliation primitives; no live credentials or network calls."""
from decimal import Decimal, InvalidOperation

def reconcile(payment, reference, cents, currency='BRL'):
    """Use only a payment retrieved server-side from the provider, never browser input."""
    try:
        amount=Decimal(str(payment['transaction_amount']))*100
        return (str(payment['external_reference'])==str(reference)
                and payment['currency_id']==currency and amount==Decimal(cents)
                and payment['status']=='approved' and payment.get('id') is not None)
    except (KeyError, InvalidOperation, TypeError, ValueError):
        return False

def split(cents, commission_bps):
    if type(cents) is not int or type(commission_bps) is not int or cents<0 or not 0<=commission_bps<=10000:
        raise ValueError('Valores inválidos')
    commission=(cents*commission_bps+5000)//10000
    return {'gross':cents,'commission':commission,'driver':cents-commission}
