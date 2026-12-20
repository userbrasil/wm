import hashlib,hmac,secrets,json,re,contextvars,os,base64
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import parse_qs,urlsplit
from http.cookies import SimpleCookie
ctx=contextvars.ContextVar('ctx')
class Proxy:
 def __init__(self,k): self.k=k
 def __getattr__(self,k): return getattr(ctx.get()[self.k],k)
 def __getitem__(self,k): return ctx.get()[self.k][k]
 def __setitem__(self,k,v): ctx.get()[self.k][k]=v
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
 def __init__(self,n): self.routes=[];self.sessions={}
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
    if os.getenv('RAILWAY_ENVIRONMENT_ID') or os.getenv('UZAR_PREVIEW_REQUIRED')=='1':
     if urlsplit(self.path).path not in ('/health','/manifest.webmanifest','/sw.js','/icon-192.png','/icon-512.png'):
      pwd=os.getenv('UZAR_PREVIEW_PASSWORD','')
      expected='Basic '+base64.b64encode(('uzar:'+pwd).encode()).decode()
      received=self.headers.get('Authorization','')
      if len(pwd)<16 or not hmac.compare_digest(received.encode(),expected.encode()):
       self.send_response(401);self.send_header('WWW-Authenticate','Basic realm="UZAR - acesso autorizado", charset="UTF-8"');self.send_header('Cache-Control','no-store');self.send_header('Content-Length','0');self.end_headers();return
    from types import SimpleNamespace
    cookie=SimpleCookie(self.headers.get('Cookie',''));sid=cookie['sid'].value if 'sid' in cookie else '';sid=sid if sid in app.sessions else secrets.token_urlsafe(32);sess=app.sessions.setdefault(sid,{})
    status=200;typ='application/json';data=b''
    try:
     n=int(self.headers.get('Content-Length','0'))
     if n>65536:abort(413)
     if self.command=='POST' and self.headers.get('Origin') and urlsplit(self.headers['Origin']).netloc!=self.headers.get('Host'):abort(403)
     form={k:v[0] for k,v in parse_qs(self.rfile.read(n).decode()).items()};ctx.set({'request':SimpleNamespace(form=form,method=self.command),'session':sess})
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
    self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Frame-Options','DENY');self.send_header('Set-Cookie','sid='+sid+'; Path=/; HttpOnly; SameSite=Strict'+('; Secure' if os.getenv('COOKIE_SECURE')=='1' else ''));self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
  ThreadingHTTPServer((host,port),Handler).serve_forever()
