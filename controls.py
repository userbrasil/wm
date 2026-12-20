"""Extensões locais de controle operacional. Não integra serviços de emergência."""
import hmac, json, os, re, math
import activation
from pathlib import Path
from miniweb import request, session, jsonify, render_template_string, abort, generate_password_hash, check_password_hash
def install(app, db):
 with db() as c:
  c.executescript("""
  CREATE TABLE IF NOT EXISTS profiles(user_id INTEGER PRIMARY KEY, name TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', vehicle TEXT NOT NULL DEFAULT '', plate TEXT NOT NULL DEFAULT '', contacts TEXT NOT NULL DEFAULT '[]', review TEXT NOT NULL DEFAULT 'pending', blocked INTEGER NOT NULL DEFAULT 0);
  CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,lat REAL,lon REAL,note TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'open',created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
  CREATE TABLE IF NOT EXISTS admin_settings(id INTEGER PRIMARY KEY CHECK(id=1), password_hash TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,action TEXT NOT NULL,target TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
  """)
 def principal():
  uid=session.get('uid')
  if not uid: abort(401)
  with db() as c:
   u=c.execute("SELECT u.id,u.email,u.role,p.name,p.phone,p.vehicle,p.plate,p.contacts,p.review,p.blocked FROM users u LEFT JOIN profiles p ON p.user_id=u.id WHERE u.id=?",(uid,)).fetchone()
  if not u: abort(401)
  if u['blocked']: abort(403)
  return dict(u)
 def admin():
  if session.get('admin') is not True: abort(401)
 @app.get('/me')
 def me():
  p=principal(); p['contacts']=json.loads(p['contacts'] or '[]'); return jsonify(p)
 @app.post('/logout')
 def logout():
  session.clear(); session.rotate(); return jsonify(ok=True)
 @app.post('/profile')
 def profile():
  u=principal(); d=request.form
  name=d.get('name','').strip(); phone=d.get('phone','').strip()
  vehicle=d.get('vehicle','').strip(); plate=re.sub(r'[^A-Z0-9]','',d.get('plate','').upper())
  if not 2<=len(name)<=100 or len(phone)>30 or len(vehicle)>100 or len(plate)>10: abort(400)
  if u['role'] in ('driver','moto') and (not vehicle or not 6<=len(plate)<=8): abort(400)
  contacts=[d.get('contact'+str(i),'').strip() for i in range(1,6)]
  contacts=[x for x in contacts if x]
  if any(len(x)>120 for x in contacts): abort(400)
  with db() as c:
   c.execute("INSERT OR IGNORE INTO profiles(user_id) VALUES (?)",(u['id'],))
   current=c.execute("SELECT vehicle,plate,review FROM profiles WHERE user_id=?",(u['id'],)).fetchone()
   review='approved' if u['role']=='passenger' else ('pending' if current['vehicle']!=vehicle or current['plate']!=plate else current['review'])
   c.execute("UPDATE profiles SET name=?,phone=?,vehicle=?,plate=?,contacts=?,review=? WHERE user_id=?",(name,phone,vehicle,plate,json.dumps(contacts),review,u['id']))
  return jsonify(ok=True,review=review)
 @app.get('/admin')
 def adminpage():
  return render_template_string(Path(__file__).with_name('admin.html').read_text())
 @app.post('/admin/activation/request')
 def admin_activation():
  d=request.form;email=activation.normalize_email(d.get('email',''));expected=os.getenv('UZAR_ADMIN_EMAIL','').strip().lower();purpose=d.get('purpose','')
  if purpose not in ('register','recover'):abort(400)
  if not activation.configured():abort(503)
  if not expected or not hmac.compare_digest(email.encode(),expected.encode()):return jsonify(ok=True)
  with db() as c:
   if purpose=='register' and c.execute('SELECT 1 FROM admin_settings WHERE id=1').fetchone():abort(409)
  activation.issue(db,email,'admin',purpose)
  return jsonify(ok=True)
 @app.post('/admin/setup')
 @app.post('/admin/recover')
 def adminsetup():
  d=request.form; email=os.environ.get('UZAR_ADMIN_EMAIL','').strip().lower();password=d.get('password','');code=d.get('code','').strip();recovering=request.path=='/admin/recover'
  if not email or not hmac.compare_digest(d.get('email','').strip().lower().encode(),email.encode()):abort(403)
  if not 14<=len(password)<=128 or password!=d.get('confirm'):abort(400)
  if recovering or activation.configured(): activation.verify(db,email,'admin','recover' if recovering else 'register','',code)
  else:
   # Preserve existing operator bootstrap if the email provider is not yet configured.
   token=os.getenv('UZAR_ADMIN_SETUP_CODE','')
   if len(token)<24 or not hmac.compare_digest(code.encode(),token.encode()):abort(403)
  with db() as c:
   c.execute('BEGIN IMMEDIATE')
   if not recovering and c.execute('SELECT 1 FROM admin_settings WHERE id=1').fetchone():abort(409)
   c.execute('INSERT OR REPLACE INTO admin_settings VALUES (1,?)',(generate_password_hash(password),))
  with app.lock:
   for sid,(_,data) in list(app.sessions.items()):
    if data.get('admin'):app.sessions.pop(sid,None)
  session.clear();session.rotate()
  if not recovering:session['admin']=True
  return jsonify(ok=True)
 @app.post('/admin/login')
 def adminlogin():
  expected_email=os.environ.get('UZAR_ADMIN_EMAIL','').strip().lower()
  expected_password=os.environ.get('UZAR_ADMIN_PASSWORD','')
  d=request.form; password=d.get('password','')
  if not expected_email:abort(503)
  if len(password)>128 or not hmac.compare_digest(d.get('email','').strip().lower().encode(),expected_email.encode()):abort(403)
  with db() as c:
   stored=c.execute('SELECT password_hash FROM admin_settings WHERE id=1').fetchone()
  if stored:valid=check_password_hash(stored['password_hash'],password)
  else:valid=len(expected_password)>=14 and hmac.compare_digest(password.encode(),expected_password.encode())
  if not valid:abort(403)
  session.clear();session.rotate();session['admin']=True
  return jsonify(ok=True)
 @app.get('/admin/users')
 def adminusers():
  admin()
  with db() as c:
   rows=c.execute("SELECT u.id,u.email,u.role,p.name,p.vehicle,p.plate,COALESCE(p.review,'pending') review,COALESCE(p.blocked,0) blocked FROM users u LEFT JOIN profiles p ON p.user_id=u.id ORDER BY u.id").fetchall()
   return jsonify([dict(r) for r in rows])
 @app.post('/admin/user/<int:i>/<action>')
 def adminuser(i,action):
  admin()
  if action not in ('approve','reject','block','unblock'): abort(400)
  with db() as c:
   u=c.execute('SELECT role FROM users WHERE id=?',(i,)).fetchone()
   if not u: abort(404)
   c.execute("INSERT OR IGNORE INTO profiles(user_id) VALUES (?)",(i,))
   if action in ('approve','reject'):
    p=c.execute('SELECT vehicle,plate FROM profiles WHERE user_id=?',(i,)).fetchone()
    if u['role']=='passenger' or (action=='approve' and (not p['vehicle'] or not p['plate'])): abort(409)
    c.execute('UPDATE profiles SET review=? WHERE user_id=?',('approved' if action=='approve' else 'rejected',i))
   else: c.execute('UPDATE profiles SET blocked=? WHERE user_id=?',(int(action=='block'),i))
   c.execute('INSERT INTO audit(action,target) VALUES (?,?)',(action,str(i)))
  return jsonify(ok=True)
 @app.post('/sos')
 def sos():
  u=principal(); d=request.form
  lat=lon=None
  if d.get('lat') or d.get('lon'):
   try: lat=float(d['lat']);lon=float(d['lon'])
   except (KeyError, ValueError): abort(400)
   if not (math.isfinite(lat) and math.isfinite(lon) and -90<=lat<=90 and -180<=lon<=180): abort(400)
  note=d.get('note','')[:300]
  with db() as c:
   r=c.execute('INSERT INTO alerts(user_id,lat,lon,note) VALUES (?,?,?,?)',(u['id'],lat,lon,note))
   return jsonify(id=r.lastrowid,status='recorded',external_notification=False)
 @app.get('/admin/alerts')
 def adminalerts():
  admin()
  with db() as c:
   return jsonify([dict(r) for r in c.execute('SELECT a.*,u.email FROM alerts a JOIN users u ON u.id=a.user_id ORDER BY a.id DESC').fetchall()])
 @app.post('/admin/alert/<int:i>/resolve')
 def resolve(i):
  admin()
  with db() as c:
   r=c.execute("UPDATE alerts SET status='resolved' WHERE id=? AND status='open'",(i,))
   if not r.rowcount: abort(409)
   c.execute('INSERT INTO audit(action,target) VALUES (?,?)',('resolve-alert',str(i)))
  return jsonify(ok=True)
 return principal
