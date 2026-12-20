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
    env['UZAR_ADMIN_EMAIL']='admin@example.invalid'
    env['UZAR_ADMIN_PASSWORD']='local-admin-test-long'
    env['UZAR_ADMIN_SETUP_CODE']='local-admin-setup-code-123456789'
    url = 'http://127.0.0.1:'+str(port)
    proc = subprocess.Popen([sys.executable, 'app.py'], cwd=base, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def client():
        return build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    a,b,c,admin = client(),client(),client(),client()
    def call(opener, path, data=None, expected=200):
        req = Request(url+path, data=None if data is None else urlencode(data).encode(), method='GET' if data is None else 'POST')
        try:
            with opener.open(req, timeout=4) as r:
                code, body, kind = r.status, r.read(), r.headers.get('Content-Type','')
        except HTTPError as e:
            code, body, kind = e.code,e.read(),e.headers.get('Content-Type','')
        assert code == expected, (path, code, expected, body[:100])
        return json.loads(body) if 'json' in kind else body.decode()
    try:
        for _ in range(60):
            try:
                assert 'UZAR' in call(a,'/')
                break
            except OSError:
                time.sleep(.1)
        else: raise RuntimeError('Servidor não iniciou')
        assert call(client(),'/health') == {'ok':True}
        assert call(client(),'/rides', expected=401) == {}
        for opener, role in ((a,'passenger'),(b,'driver'),(c,'moto')):
            assert call(opener,'/register',{'email':role+'@example.invalid','password':'localtest123','confirm':'localtest123','role':role})['ok']
        assert 'Central UZAR' in call(admin,'/admin')
        call(client(),'/login',{'email':'unknown@example.invalid','password':'localtest123','role':'passenger'},403)
        code=call(a,'/recovery-code',{'password':'localtest123'})['recovery_code']
        call(a,'/recover',{'email':'passenger@example.invalid','role':'passenger','password':'localtest456','confirm':'localtest456','code':code})
        call(a,'/me',expected=401)
        call(a,'/login',{'email':'passenger@example.invalid','role':'passenger','password':'localtest456'})
        call(client(),'/recover',{'email':'passenger@example.invalid','role':'passenger','password':'localtest789','confirm':'localtest789','code':code},403)
        call(a,'/admin/users',expected=401)
        call(admin,'/admin/login',{'email':'admin@example.invalid','password':'incorrect'},403)
        assert call(admin,'/admin/setup',{'email':'admin@example.invalid','code':'local-admin-setup-code-123456789','password':'new-admin-password','confirm':'new-admin-password'})['ok']
        call(admin,'/logout',{})
        call(admin,'/admin/login',{'email':'admin@example.invalid','password':'local-admin-test-long'},403)
        assert call(admin,'/admin/login',{'email':'admin@example.invalid','password':'new-admin-password'})['ok']
        call(admin,'/admin/setup',{'email':'admin@example.invalid','code':'local-admin-setup-code-123456789','password':'new-admin-password','confirm':'new-admin-password'},409)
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
        call(a,'/logout',{})
        call(a,'/rides',expected=401)
        print('PASS: perfil, central, corrida, cotação por distância em linha reta, GPS autorizado por corrida, SOS interno e pagamento indisponível.')
    finally:
        proc.terminate()
        proc.wait(timeout=5)
