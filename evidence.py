"""Export local observations only. No auto-pass, no network upload."""
import csv, sqlite3, time, json
from datetime import datetime, timezone
from cryptography.hazmat.primitives import hashes
from cryptography import x509
from lab import HOME, DB

def utc(ts):
    return datetime.fromtimestamp(ts,timezone.utc).isoformat(timespec="milliseconds") if ts is not None else ""

def inventory(display=True):
    records=[]
    seen=set()
    for name in ("esp","broker","dashboard","bridge","check","cse","writer","reader","audit","internal","backend","provision"):
        cert=x509.load_pem_x509_certificate((HOME/name/"id.crt").read_bytes())
        key=cert.public_key().public_numbers()
        if key in seen: raise ValueError("Public key repeated")
        seen.add(key)
        serial=hex(cert.serial_number)
        fp=cert.fingerprint(hashes.SHA256()).hex()
        if display: print(name.ljust(11),cert.subject.rfc4514_string().ljust(22),"SHA256",fp[:20]+"...")
        records.append([name,cert.subject.rfc4514_string(),serial,fp,cert.not_valid_after_utc.isoformat()])
    if display: print("Unique public keys:",len(seen))
    return records

def retention():
    now=time.time()
    print("Read-only UTC",utc(now))
    with sqlite3.connect(DB) as db:
        for table,field,clause,days in (("samples","ts","1",1),("feed","ts","kind IN ('DATA','CSE_STORED')",1),
                            ("feed","ts","kind NOT IN ('DATA','CSE_STORED')",7),("alerts","created","1",7)):
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                print(table,"does not exist yet. Start the dashboard.");continue
            n,old=db.execute("SELECT COUNT(*),coalesce(sum("+field+"<?),0) FROM "+table+" WHERE "+clause,(now-86400*days,)).fetchone()
            print(table,days,"day(s) | rows",n,"| older than limit",old)
    print("Dashboard only. When running, expiry is checked at startup and hourly. Review file exports separately.")

def export():
    path=HOME/("Bukti-"+datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%fZ"))
    path.mkdir(exist_ok=False)
    def save(name,header,rows):
        with (path/name).open("x",encoding="utf-8-sig",newline="") as f:
            w=csv.writer(f)
            w.writerow(header)
            for row in rows:
                w.writerow([("'"+v) if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v for v in row])
    save("Sijil.csv",["Role","Subject","Serial","SHA256","Expiry UTC"],inventory(False))
    with sqlite3.connect(DB) as db:
        db.execute("BEGIN")
        events=db.execute("SELECT id,ts,layer,kind,detail FROM feed WHERE kind NOT IN ('DATA','CSE_STORED') ORDER BY id").fetchall()
        save("Events.csv",["ID","UTC","Layer","Category","Summary"],((i,utc(t),l,k,d) for i,t,l,k,d in events))
        if db.execute("SELECT name FROM sqlite_master WHERE name='alerts'").fetchone():
            rows=db.execute("SELECT id,rule_name,status,source_ts,created,visible_ts FROM alerts ORDER BY id").fetchall()
            def gap(a,b): return round(b-a,3) if a and b and b>=a else ""
            save("Alerts.csv",["ID","Rule","Status","Event UTC","Created UTC","First visible acknowledgement UTC","Event to alert seconds","Event to screen seconds"],
              ([i,r,s,utc(t),utc(a),utc(v),gap(t,a),gap(t,v)] for i,r,s,t,a,v in rows))
            samples=db.execute("SELECT ts,d1,s1,d2,s2 FROM samples ORDER BY ts DESC LIMIT 90").fetchall()
            save("Parking.csv",["Sensor UTC","P1 cm","P1","P2 cm","P2"],([utc(t),a,b,c,d] for t,a,b,c,d in reversed(samples)))
        else: print("The dashboard tables do not exist yet. Start the dashboard and export again.")
    print("Evidence folder",path)
    print("Match the timestamps to the recording. Do not share the entire private folder.")
