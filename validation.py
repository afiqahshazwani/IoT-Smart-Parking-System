import time
def check(p,from_mqtt=False):
    if not isinstance(p,dict): raise ValueError("Object required")
    fields={"device_id","dist_1","dist_2","slot_1","slot_2","ts"}
    if from_mqtt: fields.add("originator")
    if p.get("device_id")!="ESP32_PARK_01" or (from_mqtt and p.get("originator")!="AE-ESP32-PARK01"):
        raise ValueError("Device or origin mismatch")
    if set(p)!=fields or type(p["ts"]) is not int or abs(int(time.time())-p["ts"])>30:
        raise ValueError("Timestamp or fields")
    for n in ("1","2"):
        d,s=p["dist_"+n],p["slot_"+n]
        if d is None and s=="NO_SIGNAL": continue
        if type(d) is not int or not 2<=d<=400 or s!=("OCCUPIED" if d<=5 else "VACANT"):
            raise ValueError("Invalid P"+n)
