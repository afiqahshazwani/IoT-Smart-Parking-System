"""oneM2M lab. All destinations and allowed routes are fixed to this PC."""
import http.client, ssl, json, hashlib, uuid, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from lab import HOME, event, write, secret
from cryptography import x509
from cryptography.hazmat.primitives import hashes
BASE="/Mobius"
TARGET=BASE+"/FiParking01/telemetry"
ORIGINS={"writer":"CFiBridge01","reader":"CFiRead01","audit":"CFiAudit01"}
HOST="127.0.0.1"
_tls=threading.local()

def context(role,server=False):
    c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    c.minimum_version=ssl.TLSVersion.TLSv1_2
    c.load_verify_locations(str(HOME/"ca.crt"))
    c.verify_mode=ssl.CERT_REQUIRED
    if role: c.load_cert_chain(str(HOME/role/"id.crt"),str(HOME/role/"id.key"))
    return c

def request(method,path,origin,payload=None,ty=None,front=None):
    headers={"Accept":"application/json","X-M2M-RI":uuid.uuid4().hex,"X-M2M-Origin":origin,"X-M2M-RVI":"3"}
    data=None
    if payload is not None:
        headers["Content-Type"]="application/json"+(";ty="+str(ty) if ty else "")
        data=json.dumps(payload,separators=(",",":")).encode()
    conn=(http.client.HTTPSConnection(HOST,7580,timeout=7,context=context(getattr(_tls,"role","internal"))) if not front else
          http.client.HTTPSConnection(HOST,8443,timeout=8,context=context(front)))
    try:
        conn.request(method,path,data,headers)
        res=conn.getresponse()
        return res.status,str(res.getheader("X-M2M-RSC","")),res.read(65536)
    finally: conn.close()

def provision():
    # Do not update pre-existing namespaces. Resume only after a recorded successful creation.
    if input("Type CIPTA to add the Fi test resources to the local Mobius instance > ")!="CIPTA": return
    _tls.role="provision"
    admin=json.loads((HOME/"MobiusLab"/"conf.json").read_bytes())["superUser"]
    if not admin or len(admin)>45 or admin in ORIGINS.values() or admin in ("S","C","CFiParking01","all","*"):
        raise SystemExit("Use the dedicated administrator origin from the Fi Mobius configuration.")
    state=HOME/"provision.json"
    done=json.loads(state.read_bytes()) if state.exists() else {}
    def change(label,method,path,user,body,ty=None):
        if label in done: return
        code,rsc,raw=request(method,path,user,body,ty)
        print(label,code,rsc)
        if (code,rsc)!=((201,"2001") if method=="POST" else (200,"2004")):
            raise SystemExit("STOP. Check the response status code (RSC). Keep the original resources intact. Use an authorized superuser only during setup.")
        if ty==2 and json.loads(raw)["m2m:ae"]["aei"]!=user:
            raise SystemExit("AE-ID mismatch. Check the Mobius version.")
        done[label]=True
        write(state,json.dumps(done))
    mgmt={"acor":[admin],"acop":63}
    def policy(rn,extra):
        return {"m2m:acp":{"rn":rn,"pv":{"acr":[mgmt]+extra},"pvs":{"acr":[mgmt]}}}
    change("policy-AE","POST",BASE,admin,policy("FiAELock01",[]),1)
    change("policy-data","POST",BASE,admin,policy("FiDataLock01",[
        {"acor":[ORIGINS["writer"]],"acop":1},{"acor":[ORIGINS["reader"]],"acop":2}]),1)
    for rn in ("FiParking01","FiBridge01","FiRead01","FiAudit01"):
        change(rn,"POST",BASE,"C"+rn,{"m2m:ae":{"rn":rn,"api":"A.unikl."+rn,"rr":False}},2)
        change("lock-"+rn,"PUT",BASE+"/"+rn,admin,{"m2m:ae":{"acpi":[BASE+"/FiAELock01"]}})
    change("telemetry","POST",BASE+"/FiParking01",admin,{"m2m:cnt":{"rn":"telemetry","mni":1000}},3)
    change("lock-telemetry","PUT",TARGET,admin,{"m2m:cnt":{"acpi":[BASE+"/FiDataLock01"]}})
    for rn in ("FiParking01","FiBridge01","FiRead01","FiAudit01","FiParking01/telemetry"):
        path=BASE+"/"+rn
        ok,rsc,raw=request("GET",path,admin)
        obj=json.loads(raw).get("m2m:cnt" if "/" in rn else "m2m:ae",{})
        if ok!=200 or not obj.get("acpi"):
            raise SystemExit("Check the ACPI for "+rn)
        probe="reader" if rn=="FiAudit01" else "audit"
        deny,reason,_=request("GET",path,ORIGINS[probe])
        print(rn, probe,deny,reason)
        if (deny,reason)!=(403,"4103"): raise SystemExit("STOP. The access policy could not be verified.")
    write(HOME/"acp-checked.json",json.dumps({"checks":5}))
    print("Local ACP checks passed. Repeat the test over mTLS.")

def fingerprint(role):
    return x509.load_pem_x509_certificate((HOME/role/"id.crt").read_bytes()).fingerprint(hashes.SHA256())

def bound_origin(role, values):
    return role in ORIGINS and values == [ORIGINS[role]]

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def reply(self,status,body=b'{}',rsc=""):
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        if rsc.isdigit(): self.send_header("X-M2M-RSC",rsc)
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def dispatch(self):
        fp=hashlib.sha256(self.connection.getpeercert(binary_form=True)).digest()
        role=self.server.roles.get(fp)
        if not bound_origin(role, self.headers.get_all("X-M2M-Origin")):
            event("CSE edge","CERT_ORIGIN_DENIED","Certificate and Origin do not match")
            return self.reply(403)
        if self.path not in (TARGET,TARGET+"/la") or (self.command=="POST" and self.path!=TARGET):
            return self.reply(404)
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length",[]))>1:
            return self.reply(400)
        data=None
        if self.command=="POST":
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=2048: raise ValueError
                data=json.loads(self.rfile.read(n))
                if set(data)!={"m2m:cin"} or set(data["m2m:cin"])!={"con"}: raise ValueError
                from validation import check
                check(data["m2m:cin"]["con"])
            except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
                event("CSE edge","INPUT_DENIED","Invalid telemetry format")
                return self.reply(400)
        try:
            code,rsc,raw=request(self.command,self.path,ORIGINS[role],data,4 if data else None)
        except (OSError,http.client.HTTPException):
            event("CSE edge","CSE_UNAVAILABLE","No reply from Mobius")
            return self.reply(502)
        if (code,rsc)==(403,"4103"):
            event("Mobius","ACP_DENIED_4103","Rejected by Mobius • "+role)
        elif self.command=="POST":
            event("Mobius","CSE_STORED" if (code,rsc)==(201,"2001") else "CSE_WRITE_ERROR",
                  "HTTP %s / RSC %s"%(code,rsc[:8]))
        self.reply(code,raw,rsc)
    do_GET=do_POST=dispatch

class Front(ThreadingHTTPServer):
    def get_request(self):
        sock,address=super().get_request()
        sock.settimeout(6)
        try: return self.ctx.wrap_socket(sock,server_side=True),address
        except OSError:
            sock.close()
            event("CSE edge","CSE_TLS_DENIED","TLS handshake failed")
            raise

def serve():
    with Front((HOST,8443),Handler) as s:
        s.ctx=context("cse",True)
        s.roles={fingerprint(role):role for role in ORIGINS}
        print("CSE edge • https://127.0.0.1:8443 • mTLS backend 7580",flush=True)
        s.serve_forever()

def test(role):
    path=TARGET+("/la" if role=="reader" else "")
    code,rsc,body=request("GET",path,ORIGINS[role],front=role)
    print("HTTP",code,"RSC",rsc)
    if role=="reader" and (code,rsc)==(200,"2000"):
        cin=json.loads(body)["m2m:cin"]
        print({k:cin.get(k) for k in ("ri","ct","con")})
    elif role!="audit" or (code,rsc)!=(403,"4103"):
        raise SystemExit("Test failed. Check the ACP, the latest record and the Mobius logs.")
