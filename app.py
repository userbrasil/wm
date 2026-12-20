import os, sqlite3, secrets, json, urllib.request, re, hashlib, hmac
from miniweb import Flask, request, session, jsonify, render_template_string, abort
from miniweb import generate_password_hash, check_password_hash
from pathlib import Path
from controls import install
from geo import install as install_geo
app=Flask(__name__); app.secret_key=os.environ.get('SECRET_KEY') or secrets.token_hex(32)
def db():
 c=sqlite3.connect(os.environ.get('DB_PATH','uzar.db')); c.row_factory=sqlite3.Row; return c
with db() as c:
 c.executescript('CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,role TEXT); CREATE TABLE IF NOT EXISTS rides(id INTEGER PRIMARY KEY, passenger INTEGER, driver INTEGER, origin TEXT,destination TEXT,price INTEGER,status TEXT,kind TEXT,method TEXT);')
principal=install(app,db)
consume_quote=install_geo(app,db,principal)
with db() as c:
 c.execute('CREATE TABLE IF NOT EXISTS account_recovery(user_id INTEGER PRIMARY KEY, code_hash TEXT NOT NULL)')
def credentials(d):
 email=d.get('email','').strip().lower(); password=d.get('password',''); role=d.get('role','passenger')
 if getattr(request,'app_role',None) and request.app_role!=role: abort(403)
 if role not in ('passenger','driver','moto') or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(email)>254 or not 8<=len(password)<=128: abort(400)
 return email,password,role
def signin(u):
 session.clear();session.rotate();session['uid']=u['id'];session['role']=u['role']
def recovery(c,uid):
 code=secrets.token_urlsafe(24); digest=hashlib.sha256(code.encode()).hexdigest()
 c.execute('INSERT OR REPLACE INTO account_recovery VALUES (?,?)',(uid,digest));return code
@app.post('/register')
def register():
 d=request.form; email,password,role=credentials(d)
 if password!=d.get('confirm'):abort(400)
 with db() as c:
  try: cur=c.execute('INSERT INTO users(email,password,role) VALUES(?,?,?)',(email,generate_password_hash(password),role))
  except sqlite3.IntegrityError:abort(409)
  uid=cur.lastrowid;code=recovery(c,uid); signin({'id':uid,'role':role})
 return jsonify(ok=True,recovery_code=code)
@app.post('/account')
@app.post('/login')
def account():
 email,password,role=credentials(request.form)
 with db() as c:
  u=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
  if not u or not check_password_hash(u['password'],password) or u['role']!=role:abort(403)
  if c.execute('SELECT 1 FROM profiles WHERE user_id=? AND blocked=1',(u['id'],)).fetchone():abort(403)
  signin(u)
 return jsonify(ok=True)
@app.post('/recover')
def recover():
 d=request.form; email,password,role=credentials(d)
 if password!=d.get('confirm'):abort(400)
 code=d.get('code','').strip()
 if len(code)>128:abort(400)
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  u=c.execute('SELECT u.*,r.code_hash FROM users u JOIN account_recovery r ON u.id=r.user_id WHERE u.email=? AND u.role=?',(email,role)).fetchone()
  if not u or not hmac.compare_digest(u['code_hash'],hashlib.sha256(code.encode()).hexdigest()):abort(403)
  if c.execute('SELECT 1 FROM profiles WHERE user_id=? AND blocked=1',(u['id'],)).fetchone():abort(403)
  c.execute('UPDATE users SET password=? WHERE id=?',(generate_password_hash(password),u['id']))
  new_code=recovery(c,u['id'])
  session.clear();session.rotate()
  with app.lock:
   for sid,(_,data) in list(app.sessions.items()):
    if data.get('uid')==u['id']:app.sessions.pop(sid,None)
 return jsonify(ok=True,recovery_code=new_code)
@app.post('/recovery-code')
def recovery_code():
 u=principal();pwd=request.form.get('password','')
 if not 8<=len(pwd)<=128:abort(400)
 with db() as c:
  row=c.execute('SELECT password FROM users WHERE id=?',(u['id'],)).fetchone()
  if not check_password_hash(row['password'],pwd):abort(403)
  return jsonify(ok=True,recovery_code=recovery(c,u['id']))
@app.route('/rides',methods=['GET','POST'])
def rides():
 u=principal(); uid=u['id']; role=u['role']
 with db() as c:
  if request.method=='POST':
   if role!='passenger': abort(403)
   d=request.form; kind=d['kind']; method=d['method'];
   if kind not in ('driver','moto') or method not in ('cash','online'): abort(400)
   q=consume_quote(c,uid,d)
   origin=d['origin'].strip();destination=d['destination'].strip()
   if not origin or not destination or max(len(origin),len(destination))>200:abort(400)
   price=q['price'] if q else (1500 if kind=='driver' else 1000)
   r=c.execute('INSERT INTO rides(passenger,origin,destination,price,status,kind,method) VALUES(?,?,?,?,?,?,?)',(uid,origin,destination,price,'requested',kind,method)); ride_id=r.lastrowid
   if q: c.execute('INSERT INTO ride_geometry VALUES (?,?,?,?,?,?,?)',(ride_id,q['olat'],q['olon'],q['dlat'],q['dlon'],q['km'],'straight_line'))
   return jsonify(id=ride_id,price=price,source='straight_line' if q else 'fixed_provisional')
  rows=c.execute("SELECT rides.*,ride_geometry.km,CASE WHEN rides.passenger=? OR rides.driver=? THEN ride_geometry.olat END AS olat,CASE WHEN rides.passenger=? OR rides.driver=? THEN ride_geometry.olon END AS olon,CASE WHEN rides.passenger=? OR rides.driver=? THEN ride_geometry.dlat END AS dlat,CASE WHEN rides.passenger=? OR rides.driver=? THEN ride_geometry.dlon END AS dlon,COALESCE(ride_geometry.source,'fixed_provisional') as source FROM rides LEFT JOIN ride_geometry ON ride_geometry.ride_id=rides.id WHERE passenger=? OR driver=? OR (kind=? AND status=? AND ?=?)",(uid,uid,uid,uid,uid,uid,uid,uid,uid,uid,role,'requested',u['review'],'approved')).fetchall(); return jsonify([dict(r) for r in rows])
@app.post('/rides/<int:i>/<action>')
def change(i,action):
 u=principal(); uid=u['id']; role=u['role']
 with db() as c:
  if action=='accept' and (role not in ('driver','moto') or u['review']!='approved'): abort(403)
  if action=='accept': r=c.execute("UPDATE rides SET driver=?,status='accepted' WHERE id=? AND status='requested' AND kind=?",(uid,i,role))
  elif action=='cancel':
   if role!='passenger': abort(403)
   r=c.execute("UPDATE rides SET status='cancelled' WHERE id=? AND passenger=? AND status='requested'",(i,uid))
  elif action in ('start','finish'): r=c.execute('UPDATE rides SET status=? WHERE id=? AND driver=? AND status=?',('running' if action=='start' else 'finished',i,uid,'accepted' if action=='start' else 'running'))
  else: abort(400)
  if not r.rowcount: abort(409)
  if action=='finish': c.execute('DELETE FROM ride_positions WHERE ride_id=?',(i,))
 return jsonify(ok=True)
with db() as c:
 c.execute('CREATE TABLE IF NOT EXISTS ride_messages(id INTEGER PRIMARY KEY, ride_id INTEGER NOT NULL, sender INTEGER NOT NULL, body TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)')
@app.route('/chat/<int:i>',methods=['GET','POST'])
def chat(i):
 u=principal(); uid=u['id']
 with db() as c:
  r=c.execute("SELECT * FROM rides WHERE id=? AND status IN ('accepted','running') AND (passenger=? OR driver=?)",(i,uid,uid)).fetchone()
  if not r: abort(403)
  if request.method=='POST':
   body=request.form.get('body','').strip()
   if not body or len(body)>500: abort(400)
   count=c.execute('SELECT count(*) FROM ride_messages WHERE ride_id=? AND sender=?',(i,uid)).fetchone()[0]
   if count>=200: abort(429)
   c.execute('INSERT INTO ride_messages(ride_id,sender,body) VALUES(?,?,?)',(i,uid,body))
   return jsonify(ok=True)
  rows=c.execute('SELECT id,sender,body,created_at FROM ride_messages WHERE ride_id=? ORDER BY id',(i,)).fetchall()
  return jsonify([dict(row) for row in rows])
from mercado_pago import install as install_mp
install_mp(app,db,principal,request,jsonify,abort)
@app.get('/health')
def health():
 try:
  with db() as c: c.execute('SELECT id FROM rides LIMIT 1').fetchall()
 except sqlite3.Error: return jsonify(ok=False),503
 return jsonify(ok=True)
APP_PROFILES={'passageiro':('passenger','UZAR Passageiro'),'moto':('moto','UZAR Moto'),'carro':('driver','UZAR Carro')}
def profile_page(slug=None):
 role,name=APP_PROFILES[slug] if slug else ('','UZAR Mobilidade')
 prefix='/'+slug if slug else ''
 return render_template_string(Path(__file__).with_name('home.html').read_text()
      .replace('__APP_NAME__',name).replace('__APP_ROLE__',role).replace('__APP_PREFIX__',prefix))
@app.get('/')
def home(): return profile_page()
@app.get('/passageiro')
@app.get('/passageiro/')
def passenger_page(): return profile_page('passageiro')
@app.get('/motorista')
@app.get('/motorista/')
@app.get('/carro')
@app.get('/carro/')
def driver_page(): return profile_page('carro')
@app.get('/motociclista')
@app.get('/motociclista/')
@app.get('/moto')
@app.get('/moto/')
def moto_page(): return profile_page('moto')
@app.get('/manifest.webmanifest')
def webmanifest(): return ('asset','application/manifest+json',Path(__file__).with_name('manifest.webmanifest').read_bytes())
@app.get('/<slug>/manifest.webmanifest')
def individual_manifest(slug):
 if slug not in APP_PROFILES: abort(404)
 _,name=APP_PROFILES[slug]
 prefix='/'+slug+'/'
 manifest=json.loads(Path(__file__).with_name('manifest.webmanifest').read_text())
 manifest.update(id=prefix,name=name,short_name=name,start_url=prefix,scope=prefix)
 for icon in manifest['icons']: icon['src']=prefix+icon['src'].lstrip('/')
 return ('asset','application/manifest+json',json.dumps(manifest,ensure_ascii=False).encode())
@app.get('/<slug>/icon-192.png')
@app.get('/<slug>/icon-512.png')
def individual_icon(slug):
 if slug not in APP_PROFILES: abort(404)
 filename=request.path.rsplit('/',1)[-1]
 return ('asset','image/png',Path(__file__).with_name(filename).read_bytes())
@app.get('/sw.js')
def sw(): return ('asset','application/javascript; charset=utf-8',Path(__file__).with_name('sw.js').read_bytes())
@app.get('/icon-192.png')
def icon192(): return ('asset','image/png',Path(__file__).with_name('icon-192.png').read_bytes())
@app.get('/icon-512.png')
def icon512(): return ('asset','image/png',Path(__file__).with_name('icon-512.png').read_bytes())
if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.environ.get('PORT',8000)))
