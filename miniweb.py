import hashlib,hmac,secrets,json,re,contextvars,os,base64,time,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import parse_qs,urlsplit
from http.cookies import SimpleCookie
ctx=contextvars.ContextVar('ctx')
class Proxy:
 def __init__(self,k): self.k=k
 def __getattr__(self,k): return getattr(ctx.get()[self.k],k)
 def __getitem__(self,k): return ctx.get()[self.k][k]
 def __setitem__(self,k,v): ctx.get()[self.k][k]=v
 def rotate(self): ctx.get()["rotate"]=True
request=Proxy('request');session=Proxy('session')
class Error(Exception): pass
def abort(n): raise Error(n)
def jsonify(x=None,**kw): return ('json',x if x is not None else kw)
def render_template_string(s): return s
def generate_password_hash(p):
 salt=secrets.token_hex(16);return salt+':'+hashlib.scrypt(p.encode(),salt=salt.encode(),n=16384,r=8,p=1).hex()
def check_password_hash(h,p):
 salt,v=h.split(':');return hmac.compare_digest(v,hashlib.scrypt(p.encode(),salt=salt.encode(),n=16384,r=8,p=1).hex())
class Flask:
 def __init__(self,n): self.routes=[];self.sessions={};self.attempts={};self.lock=threading.Lock()
 def route(self,path,methods):
  def deco(f):
   pattern=re.sub(r'<int:(\w+)>',r'(?P<\1>[0-9]+)',path);pattern=re.sub(r'(?<!P)<(\w+)>',r'(?P<\1>[^/]+)',pattern);self.routes.append((re.compile(pattern+'$'),methods,f));return f
  return deco
 def get(self,p):return self.route(p,['GET'])
 def post(self,p):return self.route(p,['POST'])
 def run(self,host,port):
  app=self
  class Handler(BaseHTTPRequestHandler):
   def do_GET(self):self.handle_req()
   def do_POST(self):self.handle_req()
   def handle_req(self):
    # A hospedagem permanece restrita à validação até auditoria de produção.
    if os.getenv('UZAR_PREVIEW_REQUIRED', '1' if os.getenv('RAILWAY_ENVIRONMENT_ID') else '0')=='1':
     if urlsplit(self.path).path not in ('/health','/manifest.webmanifest','/sw.js','/icon-192.png','/icon-512.png') and not re.fullmatch(r'/(passageiro|carro|moto)/(manifest\.webmanifest|icon-(192|512)\.png)',urlsplit(self.path).path):
      pwd=os.getenv('UZAR_PREVIEW_PASSWORD','')
      expected='Basic '+base64.b64encode(('uzar:'+pwd).encode()).decode()
      received=self.headers.get('Authorization','')
      if len(pwd)<16 or not hmac.compare_digest(received.encode(),expected.encode()):
       self.send_response(401);self.send_header('WWW-Authenticate','Basic realm="UZAR - acesso autorizado", charset="UTF-8"');self.send_header('Cache-Control','no-store');self.send_header('Content-Length','0');self.end_headers();return
    from types import SimpleNamespace
    app_role=self.headers.get('X-UZAR-Role')
    if app_role not in ('passenger','driver','moto'): app_role=None
    cookie_name='sid_'+app_role if app_role else 'sid'
    cookie=SimpleCookie(self.headers.get('Cookie',''));sid=cookie[cookie_name].value if cookie_name in cookie else ''
    now=time.monotonic()
    with app.lock:
     for k,v in list(app.sessions.items()):
      if v[0]<now: app.sessions.pop(k,None)
     old=app.sessions.get(sid)
     if old and app_role and old[1].get('role')!=app_role: old=None
     sid=sid if old else secrets.token_urlsafe(32);sess=old[1] if old else {}
    status=200;typ='application/json';data=b''
    try:
     n=int(self.headers.get('Content-Length','0'))
     if n<0 or n>65536:abort(413)
     if self.command=='POST' and self.headers.get('Sec-Fetch-Site')=='cross-site':abort(403)
     path=urlsplit(self.path).path
     if self.command=='POST' and path in ('/account','/register','/login','/recover','/admin/login','/admin/setup','/activation/request','/admin/activation/request','/admin/recover'):
      with app.lock:
       key=(self.client_address[0],path)
       for k,v in list(app.attempts.items()):
        if v[0]<now: app.attempts.pop(k,None)
       deadline,count=app.attempts.get(key,(now+60,0))
       if count>=30:abort(429)
       app.attempts[key]=(deadline,count+1)
     if self.command=='POST' and self.headers.get('Origin') and urlsplit(self.headers['Origin']).netloc!=self.headers.get('Host'):abort(403)
     form={k:v[0] for k,v in parse_qs(self.rfile.read(n).decode()).items()};args={k:v[0] for k,v in parse_qs(urlsplit(self.path).query).items() if len(v)==1};ctx.set({'request':SimpleNamespace(form=form,method=self.command,args=args,headers=self.headers,path=path,app_role=app_role),'session':sess,'rotate':False})
     for pat,methods,f in app.routes:
      m=pat.fullmatch(urlsplit(self.path).path)
      if m and self.command in methods:
       r=f(**{k:int(v) if k=='i' else v for k,v in m.groupdict().items()});break
     else:abort(404)
     if isinstance(r,tuple) and isinstance(r[-1],int):r,status=r
     if isinstance(r,tuple) and r[0]=='asset':typ,data=r[1],r[2]
     elif isinstance(r,tuple):data=json.dumps(r[1],ensure_ascii=False).encode()
     else:typ='text/html; charset=utf-8';data=r.encode()
    except Error as e:status=e.args[0];data=b'{}'
    except (KeyError,ValueError):status=400;data=b'{}'
    except Exception:status=500;data=b'{}'
    with app.lock:
     if status<400 and ctx.get({}).get('rotate'):
      app.sessions.pop(sid,None);sid=secrets.token_urlsafe(32)
     if sess:
      if len(app.sessions)>=10000 and sid not in app.sessions:app.sessions.pop(next(iter(app.sessions)))
      app.sessions[sid]=(now+43200,sess)
     else:app.sessions.pop(sid,None)
    self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Frame-Options','DENY');self.send_header('Set-Cookie',cookie_name+'='+sid+'; Path=/; HttpOnly; SameSite=Strict'+('; Secure' if os.getenv('COOKIE_SECURE')=='1' else ''));self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
  ThreadingHTTPServer((host,port),Handler).serve_forever()
