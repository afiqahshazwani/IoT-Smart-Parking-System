"""Local unit checks. No messages are sent. No connection to a real device."""
from validation import check
import time
def reading(a,b):
    status=lambda d: "VACANT" if d>5 else "OCCUPIED"
    return dict(device_id="ESP32_PARK_01",originator="AE-ESP32-PARK01",ts=int(time.time()),
                slot_1=status(a),slot_2=status(b),dist_1=a,dist_2=b)
for a,b in [(5,5),(5,6),(6,5),(6,6)]:
    check(reading(a,b),True)
    print("PASS valid",a,b)
for case in [dict(dist_1=999),dict(slot_1="VACANT"),dict(ts=0),dict(device_id="UNKNOWN"),dict(dist_2=None),dict(dist_2=True)]:
    try: check({**reading(3,8),**case},True)
    except ValueError as exc: print("PASS rejected",case,str(exc))
    else: raise SystemExit("FAIL "+str(case))

from cse import bound_origin, ORIGINS
for role in ORIGINS:
    own=ORIGINS[role]
    for values,expected in [([own],True), (None,False), (["INVALID"],False), ([own,own],False)]:
        if bound_origin(role,values)!=expected:
            raise SystemExit("FAIL origin validation")
if bound_origin(None,None):
    raise SystemExit("FAIL unknown identity")
print("PASS M8 local unit test. Exact Origin required. Wrong, missing, repeated or unknown identities refused.")

# Demonstrate retention now, without touching real records or changing a clock.
from Dashboard.app import purge
import sqlite3
memory=sqlite3.connect(":memory:")
try:
    now=time.time()
    memory.executescript("CREATE TABLE samples(ts REAL); CREATE TABLE feed(kind TEXT,ts REAL); CREATE TABLE alerts(created REAL);")
    memory.executemany("INSERT INTO samples VALUES(?)",[(now,),(now-86401,)])
    memory.executemany("INSERT INTO alerts VALUES(?)",[(now,),(now-604801,)])
    memory.executemany("INSERT INTO feed VALUES(?,?)",[(k,now-age) for k in ("DATA","CSE_STORED","TEST_START") for age in (10,86401,604801)])
    purge(memory,now)
    if memory.execute("SELECT ts FROM samples").fetchall()!=[(now,)] or memory.execute("SELECT created FROM alerts").fetchall()!=[(now,)]:
        raise SystemExit("FAIL retention boundaries")
    if dict(memory.execute("SELECT kind,count(*) FROM feed GROUP BY kind"))!={"DATA":1,"CSE_STORED":1,"TEST_START":2}:
        raise SystemExit("FAIL event retention")
    print("PASS M12 local unit test. Dashboard retention 24 h / 7 days. Memory-only sample rows.")
finally:
    memory.close()
