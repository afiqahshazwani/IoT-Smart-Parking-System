"""Run via fi.py dashboard. Local, non-debug UI, dedicated lab DB."""
import json, math, statistics, sqlite3, secrets, threading, time
from collections import deque
from datetime import datetime, timezone, timedelta
from flask import Flask, request, abort, jsonify, render_template, redirect, session
from werkzeug.security import check_password_hash
from waitress import serve
from paho.mqtt import client as mqtt
from lab import HOME, DB, DEVICE, TOPIC, active, event
from cse import context
from validation import check

app=Flask(__name__)
app.config.update(SESSION_COOKIE_NAME="fi_session",SESSION_COOKIE_SAMESITE="Strict",
                  SESSION_COOKIE_HTTPONLY=True,MAX_CONTENT_LENGTH=4096,
                  PERMANENT_SESSION_LIFETIME=timedelta(minutes=30))
lock=threading.RLock()
current={"mqtt_connected":False,"onem2m_status":"Waiting","updated_at":"Waiting",
         "slot_1":"WAITING","slot_2":"WAITING","dist_1":None,"dist_2":None}
hist=[deque(maxlen=25),deque(maxlen=25)]
last_seen=0
bad_logins=deque(maxlen=50)
def db():
    con=sqlite3.connect(DB,timeout=10)
    con.row_factory=sqlite3.Row
    return con

def utc(ts):
    return datetime.fromtimestamp(ts,timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

def init():
    global accounts,policy,last_ts
    app.secret_key=(HOME/"cookie.key").read_bytes()
    accounts=json.loads((HOME/"accounts.json").read_bytes())
    policy=active()
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY,rule_name TEXT,detail TEXT,severity TEXT,status TEXT DEFAULT 'OPEN',created REAL)")
        columns={r["name"] for r in c.execute("PRAGMA table_info(alerts)")}
        for column in ("source_ts","visible_ts"):
            if column not in columns: c.execute("ALTER TABLE alerts ADD COLUMN "+column+" REAL")
        c.execute("CREATE TABLE IF NOT EXISTS samples(ts INTEGER PRIMARY KEY,d1 INT,d2 INT,s1 TEXT,s2 TEXT)")
        last_ts=c.execute("SELECT coalesce(max(ts),0) FROM samples").fetchone()[0]
    print("Signed config",policy,flush=True)

def process_logs():
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        for row in c.execute("SELECT * FROM feed WHERE seen=0 ORDER BY id LIMIT 200").fetchall():
            k=row["kind"]
            if k=="CSE_STORED": current["onem2m_status"]="201 / 2001 at "+utc(row["ts"])[11:19]+" UTC"
            if k=="CSE_WRITE_ERROR" or k=="CSE_UNAVAILABLE": current["onem2m_status"]=k
            if k not in {"SETUP","CSE_STORED","LOGIN_OK","RESOLVED","DATA","RECONNECT","TEST_START","CONFIG_APPLIED","CERT_RENEWED","CERT_REVOKED"}:
                level="MEDIUM" if k in {"Z_ANOMALY","STALE","NO_SIGNAL"} else "HIGH"
                c.execute("INSERT INTO alerts(rule_name,detail,severity,created,source_ts) VALUES(?,?,?,?,?)",
                          (k,row["detail"],level,time.time(),row["ts"]))
            c.execute("UPDATE feed SET seen=1 WHERE id=?",(row["id"],))

def purge(c,now):
    """Apply the same retention rules to each dashboard database."""
    c.execute("DELETE FROM samples WHERE ts<?",(now-86400,))
    c.execute("DELETE FROM feed WHERE (kind IN ('DATA','CSE_STORED') AND ts<?) OR ts<?",(now-86400,now-7*86400))
    c.execute("DELETE FROM alerts WHERE created<?",(now-7*86400,))

def monitor():
    last_purge=0
    while True:
        try:
            with lock:
                if last_seen and time.monotonic()-last_seen>policy["stale_seconds"] and current["slot_1"]!="OFFLINE":
                    current.update(slot_1="OFFLINE",slot_2="OFFLINE",dist_1=None,dist_2=None)
                    event("Device","STALE","No recent valid reading")
            if time.time()-last_purge>3600:
                with db() as c:
                    now=time.time()
                    purge(c,now)
                last_purge=time.time()
            with lock: process_logs()
        except sqlite3.Error as exc: print("DB monitor:",exc)
        time.sleep(0.5)

def ingest(p):
    global last_seen,last_ts
    check(p,True)
    with lock:
        if p["ts"]<=last_ts: raise ValueError("Duplicate or older sample")
        vals=p["dist_1"],p["dist_2"]
        with db() as c:
            c.execute("INSERT INTO samples VALUES(?,?,?,?,?)",(p["ts"],*vals,p["slot_1"],p["slot_2"]))
        for i,d in enumerate(vals):
            h=hist[i]
            if d is None:
                if current["slot_"+str(i+1)]!="NO_SIGNAL": event("Device","NO_SIGNAL","P%d has no echo"%(i+1))
            else:
                if len(h)>=10:
                    z=abs(d-statistics.mean(h))/max(1.0,statistics.pstdev(h))
                    if z>=3.2: event("Device","Z_ANOMALY","P%d distance change z=%.2f"%(i+1,z))
                h.append(d)
        last_seen,last_ts=time.monotonic(),p["ts"]
        current.update({k:p[k] for k in ("dist_1","dist_2","slot_1","slot_2")})
        current["updated_at"]=utc(time.time())
        event("Device","DATA",f'P1 {p["slot_1"]} / P2 {p["slot_2"]}')

def message(client,userdata,msg):
    if msg.retain or msg.topic!=TOPIC: return
    try:
        if len(msg.payload)>1024: raise ValueError
        ingest(json.loads(msg.payload))
    except (TypeError,ValueError,OverflowError,RecursionError):
        event("Application","INPUT_REJECTED","Invalid, delayed or duplicate message. Display unchanged.")
    except sqlite3.Error as e: print("DB:",e)

def connected(client,data,flags,code,props):
    current["mqtt_connected"]=not code.is_failure
    if not code.is_failure: client.subscribe(TOPIC)
    print("MQTT",code,flush=True)

@app.before_request
def guard():
    if request.host.split(":")[0] not in ("127.0.0.1","localhost"): abort(403)
    if request.method=="POST":
        token=request.headers.get("X-Fi-CSRF") or request.form.get("csrf","")
        if not token or not secrets.compare_digest(token.encode(),session.get("csrf","").encode()): abort(403)
    if request.path!="/login" and session.get("user") not in accounts:
        if request.path.startswith("/api/"): abort(401)
        return redirect("/login")

@app.after_request
def headers(resp):
    resp.headers["Cache-Control"]="no-store"
    resp.headers["X-Frame-Options"]="DENY"
    resp.headers["X-Content-Type-Options"]="nosniff"
    resp.headers["Referrer-Policy"]="no-referrer"
    return resp

@app.route("/login",methods=["GET","POST"])
def login():
    session.setdefault("csrf",secrets.token_hex(32))
    if request.method=="GET": return render_template("login.html")
    if len(bad_logins)>=6 and time.monotonic()-bad_logins[-6]<60: abort(429)
    u=request.form.get("user","")
    if not check_password_hash(accounts.get(u,accounts["fi_view"]),request.form.get("password","")) or u not in accounts:
        bad_logins.append(time.monotonic())
        event("Application","LOGIN_DENIED","Sign-in refused")
        return render_template("login.html",error=True),401
    session.clear()
    session.update(user=u,csrf=secrets.token_hex(32))
    session.permanent=True
    event("Application","LOGIN_OK",u)
    return redirect("/")

@app.post("/logout")
def logout():
    session.clear()
    return redirect("/login")

@app.get("/")
def index():
    return render_template("index.html",demo=False,db_name=DB.name,policy=policy)

@app.get("/api/dashboard")
def data():
    with lock: status=current.copy()
    with db() as c:
        alerts=[dict(r,created_at=utc(r["created"])) for r in c.execute("SELECT * FROM alerts WHERE status='OPEN' ORDER BY id DESC LIMIT 50")]
        total=c.execute("SELECT count(*) FROM alerts WHERE status='OPEN'").fetchone()[0]
        denials=c.execute("SELECT count(*) FROM alerts WHERE rule_name='ACP_DENIED_4103'").fetchone()[0]
        events=[dict(id=r["id"],log_source=r["layer"],device_id=DEVICE if r["layer"]=="Device" else "—",
                event_type=r["kind"],summary=r["detail"],severity="INFO" if r["kind"] in ("DATA","CSE_STORED","SETUP","LOGIN_OK","RESOLVED") else "EVENT",
                recorded_at=utc(r["ts"])) for r in c.execute("SELECT * FROM feed ORDER BY id DESC LIMIT 12")]
    return jsonify(current=status,alerts=alerts,total=total,denial_count=denials,events=events)

@app.post("/api/visible")
def visible():
    # Browser acknowledgement only. This never changes the status of an alert.
    data=request.get_json(silent=True)
    if not isinstance(data,list) or not 1<=len(data)<=50 or not all(type(i) is int and 0<i<2**63 for i in data):
        abort(400)
    now=time.time()
    with db() as c:
        c.executemany("UPDATE alerts SET visible_ts=? WHERE id=? AND visible_ts IS NULL AND created<=? AND status='OPEN'",
                      [(now,i,now) for i in data])
    return jsonify(ok=True)

@app.post("/api/alerts/<int:alert_id>/action")
def resolve(alert_id):
    if session["user"]!="fi_admin":
        event("Application","ROLE_DENIED","Viewer cannot resolve")
        abort(403)
    with db() as c:
        if not c.execute("UPDATE alerts SET status='RESOLVED' WHERE id=? AND status='OPEN'",(alert_id,)).rowcount:
            abort(404)
    event("Application","RESOLVED",f"fi_admin closed alert {alert_id}")
    return jsonify(ok=True)

def run():
    init()
    client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id="fi-dashboard")
    client.tls_set_context(context("dashboard"))
    client.on_connect=connected
    client.on_message=message
    client.on_disconnect=lambda *args:current.update(mqtt_connected=False)
    client.connect_async("127.0.0.1",8883)
    client.loop_start()
    threading.Thread(target=monitor,daemon=True).start()
    try:
        print("http://127.0.0.1:5001",flush=True)
        serve(app,host="127.0.0.1",port=5001)
    finally:
        client.disconnect()
        client.loop_stop()
