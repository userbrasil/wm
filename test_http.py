"""Teste HTTP local; não utiliza contas, dados nem pagamentos reais."""
import http.cookiejar, json, os, socket, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPCookieProcessor, Request
base = Path(__file__).resolve().parent
with socket.socket() as s:
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
with tempfile.TemporaryDirectory() as folder:
    env = dict(os.environ, PORT=str(port), DB_PATH=folder+'/http.db', COOKIE_SECURE='0')
    env.pop('MP_ACCESS_TOKEN', None)
    env.pop('MP_TEST_ACCESS_TOKEN', None)
    env['UZAR_PREVIEW_REQUIRED']='0'
    env['UZAR_ADMIN_EMAIL']='admin@example.invalid'
    env['UZAR_ADMIN_PASSWORD']='local-admin-test-long'
    env['UZAR_ADMIN_SETUP_CODE']='local-admin-setup-code-123456789'
    env.update(UZAR_SMTP_HOST='test.invalid',UZAR_SMTP_USER='test',UZAR_SMTP_PASSWORD='test',UZAR_SMTP_FROM='test@example.invalid',UZAR_OTP_SECRET='local-secret-only-for-http-test-123456789',UZAR_TEST_MAIL=folder+'/mail.json')
    url = 'http://127.0.0.1:'+str(port)
    # The delivery adapter is replaced only in the isolated subprocess, never in production.
    runner="import activation,os,json; from pathlib import Path; activation.send=lambda email,purpose,code:Path(os.environ['UZAR_TEST_MAIL']).write_text(json.dumps({'email':email,'purpose':purpose,'code':code})); from app import app; app.run('127.0.0.1',int(os.environ['PORT']))"
    proc = subprocess.Popen([sys.executable, '-c', runner], cwd=base, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def client():
        return build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    a,b,c,admin = client(),client(),client(),client()
    def call(opener, path, data=None, expected=200, role=None):
        req = Request(url+path, data=None if data is None else urlencode(data).encode(), method='GET' if data is None else 'POST',headers={'X-UZAR-Role':role} if role else {})
        try:
            with opener.open(req, timeout=4) as r:
                code, body, kind = r.status, r.read(), r.headers.get('Content-Type','')
        except HTTPError as e:
            code, body, kind = e.code,e.read(),e.headers.get('Content-Type','')
        assert code == expected, (path, code, expected, body[:100])
        return json.loads(body) if 'json' in kind else (body if 'image/' in kind else body.decode())
    try:
        for _ in range(60):
            try:
                assert 'UZAR' in call(a,'/')
                break
            except OSError:
                time.sleep(.1)
        else: raise RuntimeError('Servidor não iniciou')
        assert call(client(),'/health') == {'ok':True}
        for slug,role,name in [('passageiro','passenger','UZAR Passageiro'),('moto','moto','UZAR Moto'),('carro','driver','UZAR Carro')]:
            page=call(client(),'/'+slug+'/')
            assert f'<title>{name}</title>' in page and f'data-app-role="{role}"' in page
            assert f'href="/{slug}/manifest.webmanifest"' in page
            manifest=call(client(),'/'+slug+'/manifest.webmanifest')
            assert manifest['id']==manifest['start_url']==manifest['scope']=='/'+slug+'/'
            assert manifest['name']==name
            for icon in manifest['icons']:
                assert call(client(),icon['src']).startswith(b'\x89PNG')
        call(client(),'/invalid/manifest.webmanifest',expected=404)
        assert 'UZAR Carro' in call(client(),'/motorista')
        assert 'UZAR Moto' in call(client(),'/motociclista')
        assert call(client(),'/rides', expected=401) == {}
        def request_code(opener, email, role, purpose, phone='', admin_code=False):
            result=call(opener,'/admin/activation/request' if admin_code else '/activation/request',{'email':email,'role':role,'purpose':purpose,'phone':phone})
            assert result=={'ok':True}  # no code or secret in the HTTP response
            message=json.loads(Path(env['UZAR_TEST_MAIL']).read_text())
            assert message['email']==email and message['purpose']==purpose and len(message['code'])==6
            return message['code']
        for index,(opener, role) in enumerate(((a,'passenger'),(b,'driver'),(c,'moto'))):
            phone='2198888000'+str(index)
            data={'email':role+'@example.invalid','password':'localtest123','confirm':'localtest123','role':role,'phone':phone,'name':'Pessoa fictícia'}
            call(opener,'/register',{**data,'code':'123456'},403)
            code=request_code(opener,data['email'],role,'register',phone)
            call(opener,'/activation/request',{'email':data['email'],'role':role,'purpose':'register','phone':phone},429)
            wrong='000000' if code!='000000' else '111111'
            call(opener,'/register',{**data,'code':wrong},403)
            assert call(opener,'/register',{**data,'code':code})=={'ok':True}
            call(opener,'/register',{**data,'code':code},403)
            assert call(client(),'/login',{'login':phone,'password':'localtest123','role':role})['ok']
        assert 'Central UZAR' in call(admin,'/admin')
        same_device=client()
        for role in ('passenger','driver','moto'):
            creds={'email':role+'@example.invalid','password':'localtest123','role':role}
            assert call(same_device,'/login',creds,role=role)['ok']
        for role in ('passenger','driver','moto'):
            assert call(same_device,'/me',role=role)['role']==role
        call(same_device,'/login',{'email':'moto@example.invalid','password':'localtest123','role':'moto'},403,role='driver')
        call(same_device,'/logout',{},role='moto')
        assert call(same_device,'/me',role='passenger')['role']=='passenger'
        assert call(same_device,'/me',role='driver')['role']=='driver'
        call(same_device,'/me',expected=401,role='moto')
        call(client(),'/login',{'email':'unknown@example.invalid','password':'localtest123','role':'passenger'},403)
        code=request_code(a,'passenger@example.invalid','passenger','recover')
        call(a,'/recover',{'email':'passenger@example.invalid','role':'passenger','password':'localtest456','confirm':'localtest456','code':code})
        call(a,'/me',expected=401)
        call(a,'/login',{'email':'passenger@example.invalid','role':'passenger','password':'localtest456'})
        call(client(),'/recover',{'email':'passenger@example.invalid','role':'passenger','password':'localtest789','confirm':'localtest789','code':code},403)
        call(a,'/admin/users',expected=401)
        call(admin,'/admin/login',{'email':'admin@example.invalid','password':'incorrect'},403)
        admin_code=request_code(admin,'admin@example.invalid','admin','register',admin_code=True)
        assert call(admin,'/admin/setup',{'email':'admin@example.invalid','code':admin_code,'password':'new-admin-password','confirm':'new-admin-password'})['ok']
        call(admin,'/logout',{})
        call(admin,'/admin/login',{'email':'admin@example.invalid','password':'local-admin-test-long'},403)
        assert call(admin,'/admin/login',{'email':'admin@example.invalid','password':'new-admin-password'})['ok']
        call(admin,'/admin/setup',{'email':'admin@example.invalid','code':admin_code,'password':'new-admin-password','confirm':'new-admin-password'},403)
        admin_code=request_code(admin,'admin@example.invalid','admin','recover',admin_code=True)
        assert call(admin,'/admin/recover',{'email':'admin@example.invalid','code':admin_code,'password':'reset-admin-password','confirm':'reset-admin-password'})['ok']
        call(admin,'/admin/users',expected=401)
        assert call(admin,'/admin/login',{'email':'admin@example.invalid','password':'reset-admin-password'})['ok']
        call(b,'/profile',{'name':'Motorista exemplo','vehicle':'Carro exemplo','plate':'ABC1D23','contact1':'Contato de teste'})
        call(c,'/profile',{'name':'Moto exemplo','vehicle':'Moto exemplo','plate':'XYZ1D44'})
        driver = call(b,'/me')['id']
        moto = call(c,'/me')['id']
        assert call(b,'/me')['review']=='pending'
        assert len(call(admin,'/admin/users'))==3
        assert call(admin,'/admin/finance')['real_enabled'] is False
        assert call(admin,'/admin/finance')['entries']==[]
        call(a,'/admin/finance',expected=401)
        call(a,'/admin/finance/simulate',{'amount':'12.59','rate':'20'},401)
        assert call(admin,'/admin/finance/simulate',{'amount':'12.59','rate':'20'})=={'gross':1259,'commission':252,'driver':1007,'simulation':True,'transferred':False}
        call(admin,'/admin/finance/simulate',{'amount':'12.59','rate':'120'},400)
        call(a,'/payments/webhook',{},503)
        quote_data={'origin':'Local A','destination':'Local B','kind':'driver','olat':'-22.0','olon':'-43.0','dlat':'-22.03','dlon':'-43.02'}
        call(b,'/quote',quote_data,403)
        quote=call(a,'/quote',quote_data)
        assert quote['source']=='straight_line' and quote['price']>=1000 and quote['km']>3
        ride_data={'origin':'Local A','destination':'Local B','kind':'driver','method':'online','quote_id':quote['id']}
        created=call(a,'/rides',ride_data)
        assert created['price']==quote['price']
        ride=created['id']
        call(a,'/rides',ride_data,409)
        call(a,'/location/'+str(ride),expected=403)
        assert call(b,'/rides')==[]
        call(b,f'/rides/{ride}/accept',{},403)
        assert call(admin,f'/admin/user/{driver}/approve',{})['ok']
        assert call(admin,f'/admin/user/{moto}/approve',{})['ok']
        assert call(b,'/me')['review']=='approved'
        assert len(call(b,'/rides'))==1
        assert call(b,'/rides')[0]['olat'] is None
        assert call(a,'/rides')[0]['olat']==-22.0
        call(c,f'/rides/{ride}/accept',{},409)
        call(b,f'/rides/{ride}/start',{},409)
        assert call(b,f'/rides/{ride}/accept',{})['ok']
        assert call(b,'/rides')[0]['olat']==-22.0
        call(a,f'/rides/{ride}/cancel',{},409)
        assert call(a,f'/chat/{ride}',{'body':'Estou chegando'})['ok']
        assert call(b,f'/chat/{ride}')[0]['body']=='Estou chegando'
        assert call(b,f'/chat/{ride}',{'body':'Entendido'})['ok']
        assert len(call(a,f'/chat/{ride}'))==2
        call(c,f'/chat/{ride}',expected=403)
        call(c,f'/chat/{ride}',{'body':'indevido'},403)
        call(a,f'/chat/{ride}',{'body':'x'*501},400)
        assert call(a,'/location/'+str(ride))['position'] is None
        call(c,'/location/'+str(ride),expected=403)
        call(b,'/location/'+str(ride),{'lat':'-22.0','lon':'-43.0'},400)
        call(b,'/location/'+str(ride),{'lat':'200','lon':'-43.0','consent':'yes'},400)
        assert call(b,'/location/'+str(ride),{'lat':'-22.0','lon':'-43.0','consent':'yes'})['ok']
        assert call(a,'/location/'+str(ride))['position']['lat']==-22.0
        for action in ('start','finish'):
            assert call(b,f'/rides/{ride}/{action}',{})['ok']
        call(a,'/location/'+str(ride),expected=403)
        call(b,'/location/'+str(ride),{'lat':'-22.0','lon':'-43.0','consent':'yes'},403)
        call(a,f'/chat/{ride}',expected=403)
        assert call(a,'/rides')[0]['status']=='finished'
        assert call(a,f'/ratings/{ride}',{'stars':'5'})['ok']
        call(a,f'/ratings/{ride}',{'stars':'4'},409)
        call(c,f'/ratings/{ride}',{'stars':'5'},403)
        assert call(b,'/ratings/me')=={'count':1,'average':5.0}
        assert call(b,f'/ratings/{ride}',{'stars':'4'})['ok']
        assert call(a,'/ratings/me')=={'count':1,'average':4.0}
        assert call(c,'/rides')==[]
        call(a,f'/checkout/{ride}',{},503)
        call(c,f'/checkout/{ride}',{},404)
        alert = call(a,'/sos',{'lat':'-22.0','lon':'-43.0','note':'Mensagem de teste'})
        assert alert['external_notification'] is False
        assert call(admin,'/admin/alerts')[0]['id']==alert['id']
        call(a,'/admin/alerts',expected=401)
        assert call(admin,'/admin/alert/'+str(alert['id'])+'/resolve',{})['ok']
        assert call(admin,'/admin/alerts')[0]['status']=='resolved'
        call(admin,f'/admin/user/{driver}/block',{})
        call(b,'/rides',expected=403)
        call(admin,f'/admin/user/{driver}/unblock',{})
        assert call(b,'/me')['id']==driver
        call(b,'/profile',{'name':'Motorista exemplo','vehicle':'Outro carro','plate':'QAZ1D99'})
        assert call(b,'/me')['review']=='pending'
        cancelled=call(a,'/rides',{'origin':'A','destination':'B','kind':'driver','method':'cash'})['id']
        call(b,f'/rides/{cancelled}/cancel',{},403)
        assert call(a,f'/rides/{cancelled}/cancel',{})['ok']
        assert next(x for x in call(a,'/rides') if x['id']==cancelled)['status']=='cancelled'
        moto_ride=call(a,'/rides',{'origin':'Origem fictícia','destination':'Rua Albatroz (teste)','kind':'moto','method':'cash'})['id']
        assert not any(x['id']==moto_ride for x in call(b,'/rides'))
        assert any(x['id']==moto_ride for x in call(c,'/rides'))
        for action in ('accept','start','finish'):
            assert call(c,f'/rides/{moto_ride}/{action}',{})['ok']
        assert next(x for x in call(a,'/rides') if x['id']==moto_ride)['status']=='finished'
        call(a,'/logout',{})
        call(a,'/rides',expected=401)
        print('PASS: três manifestos/ícones, isolamento das sessões, perfil, central, corridas de carro e moto, cotação em linha reta, GPS autorizado, SOS interno e bloqueio de pagamento não configurado.')
    finally:
        proc.terminate()
        proc.wait(timeout=5)
