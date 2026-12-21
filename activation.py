"""Códigos individuais de ativação/recuperação, enviados exclusivamente ao e-mail."""
import hashlib, hmac, json, os, re, secrets, smtplib, ssl, time
from urllib.request import Request, urlopen
from urllib.error import URLError
from email.message import EmailMessage
from miniweb import abort

ROLES = ('passenger', 'driver', 'moto', 'admin')

def normalize_email(value):
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
        abort(400)
    return value

def normalize_phone(value):
    digits = re.sub(r'\D', '', value)
    if len(digits) in (10, 11): digits = '55' + digits
    if not re.fullmatch(r'55[1-9]\d[2-9]\d{7,8}', digits): abort(400)
    return '+' + digits

def provider():
    """Prefer HTTPS on hosting plans that block SMTP; never expose credentials."""
    if len(os.getenv('UZAR_OTP_SECRET','')) < 32:
        return None
    if all(os.getenv(k) for k in ('UZAR_BREVO_API_KEY','UZAR_EMAIL_FROM')):
        return 'brevo'
    if all(os.getenv(k) for k in ('UZAR_SMTP_HOST','UZAR_SMTP_USER','UZAR_SMTP_PASSWORD','UZAR_SMTP_FROM')):
        return 'smtp'
    return None

def configured():
    return provider() is not None

def send(email, purpose, code):
    subject = 'UZAR | ' + ('Ativação de acesso' if purpose == 'register' else 'Recuperação de senha')
    body = ('Olá!\n\nUse o código abaixo para '+('ativar seu acesso ao UZAR' if purpose=='register' else 'redefinir sua senha do UZAR')
            +'.\nEle vale por 10 minutos e só pode ser usado uma vez.\nNão compartilhe este código. Se não solicitou, ignore a mensagem.\n\nCódigo de confirmação:\n'+code)
    method=provider()
    if method=='brevo':
        payload={'sender':{'name':'UZAR Mobilidade','email':os.environ['UZAR_EMAIL_FROM']},'to':[{'email':email}],
                 'subject':subject,'textContent':body}
        request=Request('https://api.brevo.com/v3/smtp/email',data=json.dumps(payload).encode(),
                        headers={'api-key':os.environ['UZAR_BREVO_API_KEY'],'Content-Type':'application/json','Accept':'application/json'},method='POST')
        with urlopen(request,timeout=15) as response:
            if response.status!=201 or not json.loads(response.read(16384)).get('messageId'):
                raise OSError('Email delivery request not accepted')
        return
    if method!='smtp':
        raise OSError('Email delivery provider not configured')
    msg = EmailMessage()
    msg['From'] = os.environ['UZAR_SMTP_FROM']; msg['To'] = email
    msg['Subject'] = subject
    msg.set_content(body)
    host=os.environ['UZAR_SMTP_HOST']; port=int(os.getenv('UZAR_SMTP_PORT','465'))
    context=ssl.create_default_context()
    if port==465:
        server=smtplib.SMTP_SSL(host,port,timeout=12,context=context)
    else:
        server=smtplib.SMTP(host,port,timeout=12); server.starttls(context=context)
    with server:
        server.login(os.environ['UZAR_SMTP_USER'],os.environ['UZAR_SMTP_PASSWORD']); server.send_message(msg)

def install(db):
    with db() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS verification_codes(email TEXT NOT NULL, role TEXT NOT NULL, purpose TEXT NOT NULL, phone TEXT NOT NULL, digest TEXT NOT NULL, nonce TEXT NOT NULL, expiry INTEGER NOT NULL, sent INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(email,role,purpose));
        CREATE TABLE IF NOT EXISTS verified_phones(user_id INTEGER PRIMARY KEY, role TEXT NOT NULL, phone TEXT NOT NULL, UNIQUE(role,phone));''')

def digest(email,role,purpose,phone,nonce,code):
    return hmac.new(os.environ['UZAR_OTP_SECRET'].encode(), '\0'.join((email,role,purpose,phone,nonce,code)).encode(), hashlib.sha256).hexdigest()

def issue(db,email,role,purpose,phone=''):
    if not configured(): abort(503)
    now=int(time.time()); nonce=secrets.token_hex(16); code=f'{secrets.randbelow(1000000):06d}'
    value=digest(email,role,purpose,phone,nonce,code)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('DELETE FROM verification_codes WHERE expiry<?',(now-86400,))
        old=c.execute('SELECT sent FROM verification_codes WHERE email=? AND role=? AND purpose=?',(email,role,purpose)).fetchone()
        if old and old['sent']>now-60: abort(429)
        c.execute('INSERT OR REPLACE INTO verification_codes VALUES (?,?,?,?,?,?,?,?,0)',(email,role,purpose,phone,value,nonce,now+600,now))
    try: send(email,purpose,code)
    except (OSError,ValueError,smtplib.SMTPException):
        with db() as c: c.execute('DELETE FROM verification_codes WHERE email=? AND role=? AND purpose=? AND nonce=?',(email,role,purpose,nonce))
        abort(503)

def verify(db,email,role,purpose,phone,code):
    if not configured(): abort(503)
    code = re.sub(r'[\s-]', '', code)
    if not re.fullmatch(r'[0-9]{6}',code): abort(400)
    # Commit the failure counter even when the request is denied.
    ok=False
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM verification_codes WHERE email=? AND role=? AND purpose=?',(email,role,purpose)).fetchone()
        if row and row['expiry']>=int(time.time()) and row['attempts']<5 and row['phone']==phone:
            ok=hmac.compare_digest(row['digest'],digest(email,role,purpose,phone,row['nonce'],code))
            if ok: c.execute('DELETE FROM verification_codes WHERE email=? AND role=? AND purpose=?',(email,role,purpose))
            else: c.execute('UPDATE verification_codes SET attempts=attempts+1 WHERE email=? AND role=? AND purpose=?',(email,role,purpose))
    if not ok: abort(403)
