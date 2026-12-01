import os, sqlite3, secrets, hmac, hashlib, time, html, re, json, base64
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import parse_qs, urlencode
from wsgiref.simple_server import make_server
from pathlib import Path
ROOT=Path(__file__).parent
TZ=ZoneInfo('Europe/Bucharest')
DB=os.getenv('DATABASE_URL',''); PG=DB.startswith(('postgres://','postgresql://'))
SECRET=os.getenv('SECRET_KEY') or secrets.token_hex(32)
PASSWORD=os.getenv('ADMIN_PASSWORD','');
if PG and (not os.getenv('SECRET_KEY') or not PASSWORD):raise RuntimeError('Configurează SECRET_KEY și ADMIN_PASSWORD pentru server.')
PHONE='+40760368368'; IG='https://www.instagram.com/maniverse.nails?jplx=NnZteDduZjd5b2gy'
SLOTS=[f'{h:02}:{m:02}' for h in range(9,19) for m in (0,30)]
SERVICES=[('Manichiură clasică',60,60),('Ojă semipermanentă',110,90),('Construcție gel',150,120),('Întreținere gel',130,120),('Îndepărtare material',50,30),('Design pictat manual (de la / unghie)',10,30)]
def esc(x):return html.escape(str(x),quote=True)
def connect():
 if PG:
  import psycopg
  from psycopg.rows import dict_row
  return psycopg.connect(DB.replace('postgres://','postgresql://',1),row_factory=dict_row)
 c=sqlite3.connect(os.getenv('SQLITE_PATH',str(ROOT/'maniverse.db')),timeout=10);c.row_factory=sqlite3.Row;return c
def q(c,sql,args=()):return c.execute(sql.replace('?', '%s') if PG else sql,args)
def init():
 with connect() as c:
  for sql in ['CREATE TABLE IF NOT EXISTS services (id TEXT PRIMARY KEY, name TEXT NOT NULL, price INTEGER NOT NULL, duration INTEGER NOT NULL, active INTEGER NOT NULL)', 'CREATE TABLE IF NOT EXISTS bookings (id TEXT PRIMARY KEY, service TEXT NOT NULL, name TEXT NOT NULL, phone TEXT NOT NULL, email TEXT NOT NULL, day TEXT NOT NULL, hour TEXT NOT NULL, duration INTEGER NOT NULL, status TEXT NOT NULL, token TEXT NOT NULL)', 'CREATE TABLE IF NOT EXISTS slots (day TEXT NOT NULL, hour TEXT NOT NULL, booking TEXT NOT NULL, PRIMARY KEY(day,hour))','CREATE TABLE IF NOT EXISTS photos (id TEXT PRIMARY KEY, title TEXT NOT NULL, mime TEXT NOT NULL, data '+('BYTEA' if PG else 'BLOB')+' NOT NULL)','CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)']:
   q(c,sql)
  if not q(c,'SELECT 1 FROM settings WHERE key=?',('seeded',)).fetchone():
   for i,(name,price,duration) in enumerate(SERVICES):q(c,'INSERT INTO services VALUES (?,?,?,?,?)',(str(i+1),name,price,duration,1))
   q(c,'INSERT INTO settings VALUES (?,?)',('seeded','1'))
def is_live(c):
 r=q(c,'SELECT value FROM settings WHERE key=?',('published',)).fetchone()
 return bool(r and r['value']=='1')
def coming_soon():
 return '''<section class="coming-soon"><span class="eyebrow">NAIL ART STUDIO · MARIA</span><div class="soon-mark" aria-hidden="true">M<span>✧</span></div><h1>În curând.</h1><p class="soon-sub">Un univers al frumuseții, în pregătire.</p><p>Lucrăm la ultimele detalii. Galeria, serviciile, prețurile și programările vor fi disponibile după lansare.</p><span class="soon-pill">✧ &nbsp; UNDER CONSTRUCTION</span></section>'''
def sign(s):return hmac.new(SECRET.encode(),s.encode(),hashlib.sha256).hexdigest()
def cookie(env):
 return dict(x.strip().split('=',1) for x in env.get('HTTP_COOKIE','').split(';') if '=' in x)
def auth(env):
 v=cookie(env).get('mv_admin','');parts=v.split('.')
 return len(parts)==2 and parts[0].isdigit() and int(parts[0])>time.time() and hmac.compare_digest(parts[1],sign('admin:'+parts[0]))
def csrf(env):
 v=cookie(env).get('mv_csrf','');return v if re.fullmatch('[a-f0-9]{48}',v) else secrets.token_hex(24)
def form_token(env):return f'<input type="hidden" name="csrf" value="{esc(csrf(env))}">'
def fields(env):
 size=int(env.get('CONTENT_LENGTH') or 0)
 if size>8_000_000:raise ValueError('Fișier prea mare.')
 return {k:v[-1] for k,v in parse_qs(env['wsgi.input'].read(size).decode(),keep_blank_values=True).items()}
def response(start,status,body,headers=(),mime='text/html; charset=utf-8'):
 if isinstance(body,str):body=body.encode()
 start(status,[('Content-Type',mime),('Content-Length',str(len(body))),('X-Content-Type-Options','nosniff'),('Referrer-Policy','same-origin'),('X-Frame-Options','DENY'),('Cache-Control','no-store'),*headers]);return [body]
def redirect(start,path,headers=()):return response(start,'303 See Other','', [('Location',path),*headers])
def page(title,body,env):
 nav='' if env.get('mv.closed') else '<nav><a href="/#galerie">Galerie</a><a href="/#preturi">Prețuri</a><a href="/#contact">Contact</a><a class="btn small" href="/programare">Programare</a></nav>'
 footer='<a href="/admin">Agenda Mariei</a>' if env.get('mv.closed') else f'<a href="{IG}" target="_blank" rel="noopener">Instagram</a> · <a href="/admin">Agenda Mariei</a>'
 return f'''<!doctype html><html lang="ro"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#67263d"><meta name="description" content="Maniverse.nails – manichiură și nail art, programări online."><link rel="stylesheet" href="/static/style.css"><link rel="manifest" href="/static/manifest.json"><link rel="apple-touch-icon" href="/static/icon.png"><title>{esc(title)} | maniverse.nails</title></head><body><header><a class="brand" href="/">mani<span>verse</span><small>.nails</small></a>{nav}</header><main>{body}</main><footer><div><b>maniverse.nails</b> · Nail art by Maria</div><div>{footer}</div></footer><script src="/static/app.js" defer></script></body></html>'''
def render(start,title,body,env,status='200 OK'):
 secure='; Secure' if env.get('wsgi.url_scheme')=='https' or env.get('HTTP_X_FORWARDED_PROTO')=='https' else ''
 return response(start,status,page(title,body,env),[('Set-Cookie',f'mv_csrf={csrf(env)}; Path=/; HttpOnly; SameSite=Lax{secure}')])
def slot_list(hour,duration):
 i=SLOTS.index(hour);n=duration//30
 return SLOTS[i:i+n] if i+n<=len(SLOTS) else []
def valid_day(day):
 try:d=date.fromisoformat(day);today=datetime.now(TZ).date();return today<=d<=today+timedelta(days=90)
 except ValueError:return False
def available(c,day,duration):
 if not valid_day(day):return []
 taken={r['hour'] for r in q(c,'SELECT hour FROM slots WHERE day=?',(day,))};now=datetime.now(TZ)
 return [s for s in SLOTS if slot_list(s,duration) and not taken.intersection(slot_list(s,duration)) and datetime.fromisoformat(day+'T'+s).replace(tzinfo=TZ)>now]
def home(c):
 sv=q(c,'SELECT * FROM services WHERE active=1 ORDER BY id').fetchall();ph=q(c,'SELECT id,title FROM photos ORDER BY id DESC').fetchall()
 gallery=''.join(f'<figure><img src="/foto/{esc(p["id"])}" alt="{esc(p["title"])}" loading="lazy"><figcaption>{esc(p["title"])}</figcaption></figure>' for p in ph) or ''.join(f'<figure class="placeholder p{i}"><div class="spark">✧</div><figcaption>{t}<small>Fotografii în curând</small></figcaption></figure>' for i,t in enumerate(['Nude & elegant','French reinventat','Nail art','Culori de sezon','Detalii fine','Strălucire']))
 prices=''.join(f'<div class="price"><div><b>{esc(s["name"])}</b><small>{s["duration"]} min · durată orientativă</small></div><strong>{s["price"]} lei</strong></div>' for s in sv)
 return f'''<section class="hero"><div class="hero-copy"><span class="eyebrow">NAIL ART STUDIO · MARIA</span><h1>Frumusețe<br>în fiecare <em>detaliu.</em></h1><p>Manichiură îngrijită, culori care te reprezintă și modele create cu atenție. Alege momentul tău de răsfăț.</p><div class="actions"><a class="btn" href="/programare">Rezervă o programare</a><a class="outline" href="#galerie">Descoperă galeria</a></div></div><div class="hero-art"><div class="orbit"></div><span class="art-label">M / N</span><div class="art-copy">Artă la<br>vârful degetelor<span>✧</span></div></div></section><section id="galerie"><span class="eyebrow">PORTOFOLIU</span><h2>Universul manichiurii</h2><p class="muted">Explorează stilurile și inspirația Maniverse.nails.</p><div class="gallery">{gallery}</div></section><section id="preturi"><span class="eyebrow">SERVICII</span><h2>Alege ce ți se potrivește</h2><p class="muted">Prețurile și duratele serviciilor sunt afișate mai jos.</p><div class="prices">{prices}</div><a class="btn" href="/programare">Vezi orele disponibile</a></section><section id="contact" class="contact"><div><span class="eyebrow">HAI SĂ VORBIM</span><h2>Ne vedem la manichiură!</h2><p>Întrebări despre modele, servicii sau programări?</p></div><div class="contact-links"><a class="contact-link phone" href="tel:{PHONE}" aria-label="Telefon"><span class="contact-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 3H4.5A1.5 1.5 0 0 0 3 4.7C3.9 13.5 10.5 20.1 19.3 21a1.5 1.5 0 0 0 1.7-1.5V17l-5-2-1.6 2.2a14 14 0 0 1-7.6-7.6L9 8 7 3Z"/></svg><span class="contact-spark" aria-hidden="true">✧</span></span><span>Telefon</span></a><a class="contact-link whatsapp" href="https://wa.me/{PHONE[1:]}" target="_blank" rel="noopener noreferrer" aria-label="WhatsApp"><span class="contact-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.9 11.6a8.9 8.9 0 0 1-13.3 7.7L3 20.6l1.3-4.4a8.9 8.9 0 1 1 16.6-4.6Z"/><path d="M8 7.4c-.5.3-.9.9-.9 1.7 0 2.3 3.2 5.7 5.8 6.7 1.6.6 3.2.1 3.5-1.4l-2.7-1.5-1 1a9.3 9.3 0 0 1-3.1-3.2l.8-.9-1.1-2.5Z"/></svg><span class="contact-spark" aria-hidden="true">✧</span></span><span>WhatsApp</span></a><a class="contact-link instagram" href="{IG}" target="_blank" rel="noopener noreferrer" aria-label="Instagram"><span class="contact-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.4" cy="6.7" r=".8" fill="currentColor" stroke="none"/></svg><span class="contact-spark" aria-hidden="true">✧</span></span><span>Instagram</span></a></div></section>'''
def booking(c,env,params):
 sv=q(c,'SELECT * FROM services WHERE active=1 ORDER BY id').fetchall();today=datetime.now(TZ).date().isoformat();sel=params.get('service','');day=params.get('day',today)
 options=''.join(f'<option value="{esc(s["id"])}"'+(' selected' if sel==s['id'] else '')+f'>{esc(s["name"])} · {s["price"]} lei</option>' for s in sv)
 return f'''<section class="form-section"><span class="eyebrow">PROGRAMARE ONLINE</span><h1>Alege momentul tău.</h1><p>Rezervarea va fi înregistrată imediat. Maria o va putea confirma din agendă.</p><form method="post" action="/rezerva" id="booking-form">{form_token(env)}<label>Serviciu<select name="service" id="service" required><option value="">Selectează serviciul</option>{options}</select></label><label>Data<input type="date" name="day" id="day" min="{today}" max="{(datetime.now(TZ).date()+timedelta(days=90)).isoformat()}" value="{esc(day)}" required></label><label>Ora disponibilă<select name="hour" id="hour" required><option value="">Alege serviciul și data</option></select></label><div id="slot-status" class="muted" aria-live="polite"></div><label>Nume și prenume<input name="name" autocomplete="name" maxlength="100" required></label><label>Telefon<input name="phone" type="tel" autocomplete="tel" maxlength="30" required></label><label>E-mail (opțional)<input name="email" type="email" autocomplete="email" maxlength="120"></label><p class="muted">Datele sunt utilizate pentru gestionarea și confirmarea programării. Nu sunt afișate public.</p><label class="check"><input type="checkbox" name="consent" value="yes" required> Sunt de acord cu utilizarea datelor pentru programare.</label><button class="btn" type="submit">Trimite programarea</button></form></section>'''
def admin(c,env):
 live=is_live(c)
 launch_panel=f'''<div class="launch-panel"><h2>Starea site-ului: {"PUBLICAT" if live else "ÎN PREGĂTIRE"}</h2><p>{"Rezervările online sunt active." if live else "Vizitatorii văd doar pagina În curând. Prețurile, galeria și rezervările sunt ascunse."}</p><a class="outline" href="/admin/preview">Previzualizează site-ul</a><form method="post" action="/admin/publish">{form_token(env)}<input type="hidden" name="published" value="{0 if live else 1}">{'' if live else '<label><input type="checkbox" name="ready" value="yes" required> Confirm că prețurile, serviciile, orarul și informațiile sunt reale și gata de publicare.</label>'}<button class="btn">{"Revino în modul În curând" if live else "Publică site-ul și deschide programările"}</button></form></div>'''
 tok=form_token(env);rows=q(c,'SELECT * FROM bookings ORDER BY day DESC,hour DESC').fetchall();sv=q(c,'SELECT * FROM services ORDER BY id').fetchall();photos=q(c,'SELECT id,title FROM photos ORDER BY id DESC').fetchall()
 cards=''
 for r in rows:
  links='' if not r['phone'] else f'<a href="tel:{esc(r["phone"])}">Sună</a> · <a href="https://wa.me/{esc(re.sub(chr(92)+"D","",r["phone"]))}">WhatsApp</a>'
  if r['email']:links+=f' · <a href="mailto:{esc(r["email"])}">E-mail</a>'
  actions='' if r['status']=='Anulată' else f'<form class="inline" method="post" action="/admin/status">{tok}<input type="hidden" name="id" value="{esc(r["id"])}"><button name="status" value="Confirmată">Confirmă</button><button name="status" value="Anulată">Anulează</button></form>'
  cards+=f'<article class="booking"><div><b>{esc(r["day"])} · {esc(r["hour"])} · {r["duration"]} min</b><span class="tag">{esc(r["status"])}</span></div><h3>{esc(r["name"])}</h3><p>{esc(r["service"])} · {esc(r["phone"])} · {esc(r["email"])}</p>{links}{actions}</article>'
 services=''.join(f'<form class="edit" method="post" action="/admin/service">{tok}<input type="hidden" name="id" value="{esc(s["id"])}"><label>Nume<input name="name" value="{esc(s["name"])}" required></label><label>Lei<input type="number" name="price" min="0" value="{s["price"]}" required></label><label>Minute<input type="number" name="duration" min="30" max="240" step="30" value="{s["duration"]}" required></label><label>Vizibil<select name="active"><option value="1" {"selected" if s["active"] else ""}>Da</option><option value="0" {"" if s["active"] else "selected"}>Nu</option></select></label><button>Salvează</button></form>' for s in sv)
 gallery=''.join(f'<div class="admin-photo"><img src="/foto/{esc(p["id"])}" alt="{esc(p["title"])}"><p>{esc(p["title"])}</p><form method="post" action="/admin/delete-photo">{tok}<input type="hidden" name="id" value="{esc(p["id"])}"><button>Șterge</button></form></div>' for p in photos)
 return f'''<section><span class="eyebrow">SPAȚIU PRIVAT</span><h1>Agenda Mariei</h1>{launch_panel}<form method="post" action="/logout">{tok}<button>Deconectare</button></form><h2>Programări</h2>{cards or '<p>Nu există programări încă.</p>'}<h2>Blochează un interval</h2><form class="edit" method="post" action="/admin/block">{tok}<label>Data<input type="date" name="day" required></label><label>Ora<select name="hour">{''.join(f'<option>{s}</option>' for s in SLOTS)}</select></label><label>Minute<input name="duration" type="number" min="30" max="240" step="30" value="60" required></label><button>Blochează</button></form><h2>Servicii și prețuri</h2>{services}<form class="edit" method="post" action="/admin/service">{tok}<label>Serviciu nou<input name="name" required></label><label>Lei<input name="price" type="number" min="0" required></label><label>Minute<input name="duration" type="number" min="30" max="240" step="30" required></label><input type="hidden" name="active" value="1"><button>Adaugă</button></form><h2>Galerie</h2><form id="photo-form" method="post" action="/admin/photo">{tok}<label>Titlu<input name="title" maxlength="100" required></label><label>Fotografie (JPG, PNG, WebP; max. 4 MB)<input id="photo-file" type="file" accept="image/jpeg,image/png,image/webp" required></label><input type="hidden" name="data" id="photo-data"><button>Adaugă fotografia</button></form><div class="gallery">{gallery}</div></section>'''
def app(env,start):
 path=env.get('PATH_INFO','/');method=env['REQUEST_METHOD'];params={k:v[-1] for k,v in parse_qs(env.get('QUERY_STRING','')).items()}
 try:
  if path.startswith('/static/') and method=='GET':
   name=path.split('/')[-1];types={'style.css':'text/css','app.js':'text/javascript','manifest.json':'application/manifest+json','icon.png':'image/png','sw.js':'text/javascript'}
   if name in types:return response(start,'200 OK',(ROOT/'static'/name).read_bytes(),[('Service-Worker-Allowed','/')] if name=='sw.js' else [],types[name])
  with connect() as c:
   env['mv.closed']=not is_live(c)
   if env['mv.closed']:
    if path=='/api/slots':return response(start,'503 Service Unavailable','[]',mime='application/json')
    if method=='POST' and path=='/rezerva':return response(start,'503 Service Unavailable',page('În curând',coming_soon(),env))
    if method=='GET' and path=='/':return render(start,'În curând',coming_soon(),env)
    if method=='GET' and path=='/programare':return render(start,'În curând',coming_soon(),env,'503 Service Unavailable')
    if path.startswith('/foto/') and not auth(env):return response(start,'404 Not Found','')
   if method=='GET':
    if path=='/admin/preview':
     if not auth(env):return redirect(start,'/admin')
     return render(start,'Previzualizare privată','<section class="launch-panel"><b>Previzualizare privată</b> · <a href="/admin">Înapoi la administrare</a></section>'+home(c),env)
    if path=='/':return render(start,'Studio',home(c),env)
    if path=='/programare':return render(start,'Programare',booking(c,env,params),env)
    if path=='/api/slots':
     s=q(c,'SELECT * FROM services WHERE id=? AND active=1',(params.get('service',''),)).fetchone();return response(start,'200 OK',json.dumps(available(c,params.get('day',''),s['duration']) if s else []),mime='application/json')
    if path.startswith('/foto/'):
     p=q(c,'SELECT * FROM photos WHERE id=?',(path.split('/')[-1],)).fetchone()
     if p:return response(start,'200 OK',bytes(p['data']),mime=p['mime'])
    if path=='/admin':
     if auth(env):return render(start,'Agenda Mariei',admin(c,env),env)
     return render(start,'Autentificare',f'<section class="form-section"><h1>Agenda Mariei</h1><form method="post" action="/login">{form_token(env)}<label>Parolă<input name="password" type="password" autocomplete="current-password" required></label><button class="btn">Intră în agendă</button></form></section>',env)
    if path.startswith('/rezervare/'):
     r=q(c,'SELECT * FROM bookings WHERE token=?',(path.split('/')[-1],)).fetchone()
     if r:
      cancel='' if r['status']=='Anulată' else f'<form method="post" action="/anuleaza">{form_token(env)}<input type="hidden" name="token" value="{esc(r["token"])}"><button>Anulează programarea</button></form>'
      return render(start,'Rezervarea ta',f'<section class="form-section"><span class="eyebrow">REZERVAREA TA</span><h1>{esc(r["status"])}</h1><p>{esc(r["service"])} · {esc(r["day"])} · ora {esc(r["hour"])}</p><p>Păstrează linkul acestei pagini pentru a verifica starea sau a anula rezervarea.</p>{cancel}<a class="btn" href="/">Înapoi la site</a></section>',env)
   if method=='POST':
    f=fields(env)
    if not hmac.compare_digest(f.get('csrf',''),cookie(env).get('mv_csrf','!')):raise ValueError('Sesiunea a expirat. Reîncarcă pagina.')
    if path=='/login':
     if not PASSWORD or not hmac.compare_digest(f.get('password',''),PASSWORD):raise ValueError('Autentificare nereușită. Verifică parola.')
     exp=str(int(time.time()+43200));secure='; Secure' if env.get('HTTP_X_FORWARDED_PROTO')=='https' or env.get('wsgi.url_scheme')=='https' else ''
     return redirect(start,'/admin',[('Set-Cookie',f'mv_admin={exp}.{sign("admin:"+exp)}; Path=/; HttpOnly; SameSite=Strict; Max-Age=43200{secure}')])
    if path=='/logout':return redirect(start,'/admin',[('Set-Cookie','mv_admin=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict')])
    if path=='/rezerva':
     s=q(c,'SELECT * FROM services WHERE id=? AND active=1',(f.get('service',''),)).fetchone();day=f.get('day','');hour=f.get('hour','');name=f.get('name','').strip();phone=f.get('phone','').strip();email=f.get('email','').strip()
     if not s or hour not in available(c,day,s['duration']):raise ValueError('Ora nu mai este disponibilă. Alege alt interval.')
     if not name or len(name)>100 or not re.fullmatch(r'[+0-9 ()-]{7,30}',phone) or len(email)>120 or f.get('consent')!='yes':raise ValueError('Verifică numele, telefonul și acordul.')
     ident=secrets.token_hex(12);token=secrets.token_urlsafe(24)
     q(c,'INSERT INTO bookings VALUES (?,?,?,?,?,?,?,?,?,?)',(ident,s['name'],name,phone,email,day,hour,s['duration'],'Așteaptă confirmarea',token))
     for t in slot_list(hour,s['duration']):q(c,'INSERT INTO slots VALUES (?,?,?)',(day,t,ident))
     c.commit();return redirect(start,'/rezervare/'+token)
    if path=='/anuleaza':
     r=q(c,'SELECT id FROM bookings WHERE token=?',(f.get('token',''),)).fetchone()
     if not r:raise ValueError('Rezervarea nu există.')
     q(c,'UPDATE bookings SET status=? WHERE id=?',('Anulată',r['id']));q(c,'DELETE FROM slots WHERE booking=?',(r['id'],));c.commit();return redirect(start,'/rezervare/'+f['token'])
    if path.startswith('/admin/'):
     if not auth(env):return redirect(start,'/admin')
     if path=='/admin/publish':
      value=f.get('published','')
      if value not in ('0','1') or (value=='1' and f.get('ready')!='yes'):raise ValueError('Confirmă că site-ul este pregătit pentru publicare.')
      q(c,'INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('published',value))
     elif path=='/admin/status':
      st=f.get('status');ident=f.get('id');r=q(c,'SELECT * FROM bookings WHERE id=?',(ident,)).fetchone()
      if not r or st not in ('Confirmată','Anulată') or (r['status'] in ('Anulată','Blocată') and st=='Confirmată'):raise ValueError('Stare nevalidă.')
      q(c,'UPDATE bookings SET status=? WHERE id=?',(st,ident))
      if st=='Anulată':q(c,'DELETE FROM slots WHERE booking=?',(ident,))
     elif path=='/admin/block':
      d=f.get('day','');hour=f.get('hour','');dur=int(f.get('duration','0'))
      if dur not in range(30,241,30) or hour not in available(c,d,dur):raise ValueError('Interval indisponibil.')
      ident=secrets.token_hex(12);q(c,'INSERT INTO bookings VALUES (?,?,?,?,?,?,?,?,?,?)',(ident,'Interval blocat','Indisponibil','','',d,hour,dur,'Blocată',secrets.token_urlsafe(24)))
      for t in slot_list(hour,dur):q(c,'INSERT INTO slots VALUES (?,?,?)',(d,t,ident))
     elif path=='/admin/service':
      ident=f.get('id') or secrets.token_hex(6);name=f.get('name','').strip();price=int(f.get('price','-1'));dur=int(f.get('duration','0'));active=int(f.get('active','0'))
      if not name or len(name)>100 or price<0 or dur not in range(30,241,30) or active not in (0,1):raise ValueError('Date serviciu nevalide.')
      q(c,'INSERT INTO services VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,price=excluded.price,duration=excluded.duration,active=excluded.active',(ident,name,price,dur,active))
     elif path=='/admin/photo':
      title=f.get('title','').strip();raw=f.get('data','');match=re.fullmatch(r'data:(image/(?:jpeg|png|webp));base64,(.+)',raw)
      if not match or not title or len(title)>100:raise ValueError('Fotografie nevalidă.')
      mime=match[1];data=base64.b64decode(match[2],validate=True)
      if len(data)>4_000_000 or not ((mime=='image/jpeg' and data.startswith(b'\xff\xd8\xff')) or (mime=='image/png' and data.startswith(b'\x89PNG\r\n\x1a\n')) or (mime=='image/webp' and data[:4]==b'RIFF' and data[8:12]==b'WEBP')):raise ValueError('Format sau dimensiune nevalidă.')
      q(c,'INSERT INTO photos VALUES (?,?,?,?)',(str(time.time_ns()),title,mime,data))
     elif path=='/admin/delete-photo':q(c,'DELETE FROM photos WHERE id=?',(f.get('id'),))
     else:raise ValueError('Acțiune necunoscută.')
     c.commit();return redirect(start,'/admin')
  return render(start,'Pagina nu există','<section><h1>Pagina nu există.</h1><a href="/">Înapoi</a></section>',env,'404 Not Found')
 except Exception as e:
  if not isinstance(e,ValueError):
   print(type(e).__name__,flush=True);msg='Operațiunea nu a reușit. Verifică disponibilitatea și încearcă din nou.'
  else:msg=str(e)
  return render(start,'Verifică datele',f'<section class="form-section"><h1>Verifică datele</h1><p>{esc(msg)}</p><a class="btn" href="/programare">Programări</a> <a href="/admin">Agenda</a></section>',env,'400 Bad Request')
# Preserve one CSRF token for a whole request, including first visit.
_original_csrf=csrf
def csrf(env):
 if 'mv.csrf' not in env:env['mv.csrf']=_original_csrf(env)
 return env['mv.csrf']
init()
if __name__=='__main__':
 print('Maniverse.nails: http://127.0.0.1:8000',flush=True)
 make_server('127.0.0.1',int(os.getenv('PORT','8000')),app).serve_forever()
