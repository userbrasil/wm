import os, sqlite3, secrets, json, urllib.request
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
@app.post('/account')
def account():
 d=request.form; email=d['email'].strip().lower(); password=d['password']; role=d.get('role','passenger')
 if role not in ('passenger','driver','moto') or len(password)<8: abort(400)
 with db() as c:
  u=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
  if not u:
   c.execute('INSERT INTO users(email,password,role) VALUES(?,?,?)',(email,generate_password_hash(password),role)); u=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
  if not check_password_hash(u['password'],password): abort(403)
  if u['role']!=role: abort(403)
  if c.execute('SELECT 1 FROM profiles WHERE user_id=? AND blocked=1',(u['id'],)).fetchone(): abort(403)
  session.clear()
  session['uid']=u['id']; session['role']=u['role']
 return jsonify(ok=True)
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
  rows=c.execute("SELECT rides.*,ride_geometry.km,COALESCE(ride_geometry.source,'fixed_provisional') as source FROM rides LEFT JOIN ride_geometry ON ride_geometry.ride_id=rides.id WHERE passenger=? OR driver=? OR (kind=? AND status=? AND ?=?)",(uid,uid,role,'requested',u['review'],'approved')).fetchall(); return jsonify([dict(r) for r in rows])
@app.post('/rides/<int:i>/<action>')
def change(i,action):
 u=principal(); uid=u['id']; role=u['role']
 with db() as c:
  if action=='accept' and (role not in ('driver','moto') or u['review']!='approved'): abort(403)
  if action=='accept': r=c.execute("UPDATE rides SET driver=?,status='accepted' WHERE id=? AND status='requested' AND kind=?",(uid,i,role))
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
@app.get('/')
def home(): return render_template_string(Path(__file__).with_name('home.html').read_text())
@app.get('/manifest.webmanifest')
def webmanifest(): return ('asset','application/manifest+json',Path(__file__).with_name('manifest.webmanifest').read_bytes())
@app.get('/sw.js')
def sw(): return ('asset','application/javascript; charset=utf-8',Path(__file__).with_name('sw.js').read_bytes())
@app.get('/icon-192.png')
def icon192(): return ('asset','image/png',Path(__file__).with_name('icon-192.png').read_bytes())
@app.get('/icon-512.png')
def icon512(): return ('asset','image/png',Path(__file__).with_name('icon-512.png').read_bytes())
if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.environ.get('PORT',8000)))
