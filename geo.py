"""Cotações locais e compartilhamento de posição durante corrida."""
import math, secrets, time, os
from miniweb import request, jsonify, abort
def point(d,prefix):
 try: lat=float(d[prefix+'lat']); lon=float(d[prefix+'lon'])
 except (ValueError, KeyError): abort(400)
 if not (math.isfinite(lat) and math.isfinite(lon) and -90<=lat<=90 and -180<=lon<=180): abort(400)
 return lat,lon
def direct_km(origin,destination):
 a,b=map(math.radians,origin); c,d=map(math.radians,destination)
 x=math.sin((c-a)/2)**2+math.cos(a)*math.cos(c)*math.sin((d-b)/2)**2
 return 6371.0088*2*math.asin(math.sqrt(max(0,min(1,x))))
def fare(kind,km):
 rates={'driver':(500,200,1000),'moto':(400,145,600)}
 base,rate,minimum=rates[kind]
 return max(minimum,base+round(km*rate))
def install(app,db,principal):
 with db() as c:
  c.executescript("""
  CREATE TABLE IF NOT EXISTS ride_quotes(id TEXT PRIMARY KEY,user_id INTEGER NOT NULL,kind TEXT NOT NULL,origin TEXT NOT NULL,destination TEXT NOT NULL,olat REAL,olon REAL,dlat REAL,dlon REAL,km REAL NOT NULL,price INTEGER NOT NULL,expires INTEGER NOT NULL,used INTEGER NOT NULL DEFAULT 0);
  CREATE TABLE IF NOT EXISTS ride_geometry(ride_id INTEGER PRIMARY KEY,olat REAL,olon REAL,dlat REAL,dlon REAL,km REAL,source TEXT);
  CREATE TABLE IF NOT EXISTS ride_positions(ride_id INTEGER PRIMARY KEY,driver_id INTEGER NOT NULL,lat REAL NOT NULL,lon REAL NOT NULL,updated_at INTEGER NOT NULL);
  """)
 @app.post('/quote')
 def quote():
  u=principal()
  if u['role']!='passenger':abort(403)
  d=request.form; kind=d.get('kind')
  if kind not in ('driver','moto'):abort(400)
  origin=d.get('origin','').strip();destination=d.get('destination','').strip()
  if not origin or not destination or max(len(origin),len(destination))>200:abort(400)
  a=point(d,'o');b=point(d,'d');km=direct_km(a,b)
  if km>500 or km<.02:abort(400)
  price=fare(kind,km);qid=secrets.token_urlsafe(24)
  with db() as c:
   c.execute('DELETE FROM ride_quotes WHERE expires<?',(int(time.time())-86400,))
   c.execute('INSERT INTO ride_quotes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0)',(qid,u['id'],kind,origin,destination,*a,*b,km,price,int(time.time())+900))
  return jsonify(id=qid,km=round(km,2),price=price,source='straight_line',provisional=True,valid_seconds=900)
 def consume_quote(c,uid,d):
  qid=d.get('quote_id','')
  if not qid:return None
  q=c.execute('SELECT * FROM ride_quotes WHERE id=? AND user_id=? AND used=0 AND expires>=?',(qid,uid,int(time.time()))).fetchone()
  if not q or q['kind']!=d['kind'] or q['origin']!=d['origin'].strip() or q['destination']!=d['destination'].strip():abort(409)
  r=c.execute('UPDATE ride_quotes SET used=1 WHERE id=? AND used=0',(qid,))
  if not r.rowcount:abort(409)
  return q
 @app.post('/location/<int:i>')
 def update_location(i):
  u=principal(); d=request.form
  if u['role'] not in ('driver','moto'):abort(403)
  if d.get('consent')!='yes':abort(400)
  lat,lon=point(d,'')
  with db() as c:
   ride=c.execute("SELECT id FROM rides WHERE id=? AND driver=? AND status IN ('accepted','running')",(i,u['id'])).fetchone()
   if not ride:abort(403)
   c.execute('INSERT INTO ride_positions VALUES (?,?,?,?,?) ON CONFLICT(ride_id) DO UPDATE SET lat=excluded.lat,lon=excluded.lon,updated_at=excluded.updated_at',(i,u['id'],lat,lon,int(time.time())))
  return jsonify(ok=True)
 @app.get('/location/<int:i>')
 def read_location(i):
  u=principal()
  with db() as c:
   ride=c.execute("SELECT id FROM rides WHERE id=? AND (driver=? OR passenger=?) AND status IN ('accepted','running')",(i,u['id'],u['id'])).fetchone()
   if not ride:abort(403)
   row=c.execute('SELECT lat,lon,updated_at FROM ride_positions WHERE ride_id=?',(i,)).fetchone()
   return jsonify(position=dict(row) if row else None)
 return consume_quote
