"""Local lab only. Separate private state from the shareable source tree."""
import getpass, ipaddress, json, os, re, secrets, shutil, sqlite3, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import rsa, ed25519
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
from cryptography.exceptions import InvalidSignature

BASE=Path(__file__).resolve().parent
HOME=Path(os.environ.get("FI_LAB_HOME", Path.home()/"FiParkingPrivateV2")).resolve()
CA=HOME/"authority"
BR=HOME/"broker"
NR=HOME/"nodered"
PEM=ser.Encoding.PEM
DEVICE="ESP32_PARK_01"
TOPIC="uniKL/smartparking/status"
DB=HOME/"parking_secure.db"

def write(path,data):
    if isinstance(data,str): data=data.encode()
    tmp=path.with_name(path.name+".new")
    with tmp.open("wb") as stream: stream.write(data)
    if os.name!="nt": tmp.chmod(0o600)
    tmp.replace(path)

def secret(label,again=False):
    while True:
        p=getpass.getpass(label+" > ").encode()
        if not again: return p
        if not 14<=len(p)<=70:
            print("Use 14 to 70 bytes. Try again.")
        elif p!=getpass.getpass("Confirm > ").encode():
            print("The entries do not match. Try again for "+label+".")
        else: return p

def name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,cn)])

def cert(cn,key,issuer=None,signer=None,server_ips=None):
    now=datetime.now(timezone.utc)
    root=issuer is None
    issuer_name=name(cn) if root else issuer.subject
    signed_by=key if root else signer
    b=(x509.CertificateBuilder().subject_name(name(cn)).issuer_name(issuer_name)
       .public_key(key.public_key()).serial_number(x509.random_serial_number())
       .not_valid_before(now-timedelta(minutes=10)).not_valid_after(now+timedelta(days=730 if root else 180))
       .add_extension(x509.BasicConstraints(ca=root,path_length=0 if root else None),True)
       .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()),False)
       .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(signed_by.public_key()),False)
       .add_extension(x509.KeyUsage(True,False,server_ips is not None,False,False,root,root,None,None),True))
    if not root:
        purpose=ExtendedKeyUsageOID.CLIENT_AUTH if server_ips is None else ExtendedKeyUsageOID.SERVER_AUTH
        b=b.add_extension(x509.ExtendedKeyUsage([purpose]),False)
        if server_ips is not None:
            alt=[x509.DNSName("localhost"),x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            for addr in server_ips:
                alt.extend([x509.IPAddress(ipaddress.ip_address(addr)),x509.DNSName(str(addr))])
            b=b.add_extension(x509.SubjectAlternativeName(alt),False)
    return b.sign(signed_by,hashes.SHA256())

def readca():
    return (x509.load_pem_x509_certificate((HOME/"ca.crt").read_bytes()),
            ser.load_pem_private_key((CA/"ca.key").read_bytes(),secret("CA passphrase")))

def issue(authority,role,common,ips=None):
    d=HOME/role
    d.mkdir(exist_ok=True)
    k=rsa.generate_private_key(65537,2048)
    c=cert(common,k,*authority,server_ips=ips)
    write(d/"id.key",k.private_bytes(PEM,ser.PrivateFormat.TraditionalOpenSSL,ser.NoEncryption()))
    write(d/"id.crt",c.public_bytes(PEM))
    return c.serial_number

def current_leaf():
    return x509.load_pem_x509_certificate((HOME/"esp"/"id.crt").read_bytes())

def make_crl(auth,add=None):
    now=datetime.now(timezone.utc)
    path=BR/"revoked.pem"
    b=(x509.CertificateRevocationListBuilder().issuer_name(auth[0].subject)
       .last_update(now-timedelta(minutes=2)).next_update(now+timedelta(days=90)))
    if path.exists():
        old=x509.load_pem_x509_crl(path.read_bytes())
        for item in old: b=b.add_revoked_certificate(item)
    if add is not None:
        item=x509.RevokedCertificateBuilder().serial_number(add).revocation_date(now).build()
        b=b.add_revoked_certificate(item)
    write(path,b.sign(auth[1],hashes.SHA256()).public_bytes(PEM))

def device_revoked():
    return x509.load_pem_x509_crl((BR/"revoked.pem").read_bytes()).get_revoked_certificate_by_serial_number(current_leaf().serial_number) is not None

def ipv4(inp):
    v=ipaddress.IPv4Address(inp.strip())
    if not any(v in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
        raise SystemExit("Enter the private IPv4 address of the laptop Wi-Fi adapter.")
    return str(v)

def broker_files(ip):
    write(HOME/"ip.txt",ip)
    write(BR/"acl.txt",f"""user {DEVICE}
topic write {TOPIC}
topic write smartparking/connection

user fi-dashboard
topic read {TOPIC}

user fi-nodered
topic read {TOPIC}

user fi-check
topic read {TOPIC}
""")
    cfg="""allow_anonymous false
acl_file acl.txt
persistence false
log_dest stdout
log_type all
connection_messages true
"""
    for addr in ["127.0.0.1",ip]:
        cfg+=f"""
listener 8883 {addr}
cafile ../ca.crt
certfile id.crt
keyfile id.key
crlfile revoked.pem
require_certificate true
use_identity_as_username true
tls_version tlsv1.2
"""
    write(BR/"mosquitto.conf",cfg)
    sketch()

def sketch():
    d=HOME/"ParkingSecure"
    d.mkdir(exist_ok=True)
    h="#pragma once\n"
    for var,p in [("LAB_CA",HOME/"ca.crt"),("LAB_CERT",HOME/"esp/id.crt"),("LAB_KEY",HOME/"esp/id.key")]:
        h+='static const char '+var+'[] = R"FIPEM('+p.read_text().strip()+'\n)FIPEM";\n'
    h+='static const char LAB_IP[] = "'+(HOME/"ip.txt").read_text().strip()+'";\n'
    write(d/"Private.h",h)
    shutil.copyfile(BASE/"Arduino/ParkingSecure.ino",d/"ParkingSecure.ino")
    print("Open the private sketch at",d/"ParkingSecure.ino")

def event(layer,kind,detail):
    # Security log stores categories only. Never store payloads, IPs or certificate material.
    with sqlite3.connect(DB,timeout=10) as c:
        c.execute("CREATE TABLE IF NOT EXISTS feed (id INTEGER PRIMARY KEY, ts REAL, layer TEXT, kind TEXT, detail TEXT, seen INTEGER DEFAULT 0)")
        c.execute("INSERT INTO feed(ts,layer,kind,detail) VALUES(?,?,?,?)",(time.time(),layer,kind,detail))

def verify(raw,sig):
    k=ser.load_pem_public_key((HOME/"update.pub").read_bytes())
    try: k.verify(sig,raw)
    except InvalidSignature: raise ValueError("Invalid signature")
    s=json.loads(raw)
    if set(s)!={"version","stale_seconds","scope"} or s["scope"]!="fi-dashboard" or any(type(s[k])!=int for k in ("version","stale_seconds")) or not 5<=s["stale_seconds"]<=60 or not 0<s["version"]<2**31:
        raise ValueError("Configuration outside the allowed scope")
    return s

def apply(raw,sig):
    s=verify(raw,sig)
    with sqlite3.connect(HOME/"guard.db") as con:
        con.execute("CREATE TABLE IF NOT EXISTS live(slot INTEGER PRIMARY KEY, version INTEGER, raw BLOB, sig BLOB)")
        con.execute("BEGIN IMMEDIATE")
        row=con.execute("SELECT version FROM live WHERE slot=1").fetchone()
        if row and s["version"]<=row[0]: raise ValueError("The version is the same as or older than the active version and was rejected")
        con.execute("REPLACE INTO live VALUES(1,?,?,?)",(s["version"],raw,sig))
    print("Valid configuration",s)

def active():
    with sqlite3.connect(HOME/"guard.db") as c:
        v,r,s=c.execute("SELECT version,raw,sig FROM live WHERE slot=1").fetchone()
    policy=verify(r,s)
    if v!=policy["version"]: raise ValueError("Version mismatch")
    return policy

def package(key,v,seconds):
    raw=json.dumps(dict(scope="fi-dashboard",version=v,stale_seconds=seconds),sort_keys=True).encode()
    sig=key.sign(raw)
    verify(raw,sig)
    dst=HOME/"updates"/str(v)
    dst.mkdir(exist_ok=False)
    write(dst/"policy.json",raw)
    write(dst/"policy.sig",sig)
    print("Signed package",dst)
    return raw,sig

def setup(ip):
    from werkzeug.security import generate_password_hash
    import bcrypt
    if HOME.exists(): raise SystemExit("An existing setup was found. Do not overwrite it. Run the status command.")
    if HOME.is_relative_to(BASE): raise SystemExit("The private folder must be outside the project directory.")
    ip=ipv4(ip)
    print("Save five different secrets in a password manager. Your input will be hidden.")
    p=[secret(l,True) for l in ("CA","Configuration signing key passphrase","fi_admin","fi_view","fi_editor")]
    if len(set(p))!=len(p): raise SystemExit("Each secret must be unique.")
    HOME.mkdir(mode=0o700,parents=True)
    for d in (CA,NR,HOME/"updates"): d.mkdir()
    for key,n,pw in ((rsa.generate_private_key(65537,3072),"ca",p[0]),(ed25519.Ed25519PrivateKey.generate(),"update",p[1])):
        write(CA/(n+".key"),key.private_bytes(PEM,ser.PrivateFormat.PKCS8,ser.BestAvailableEncryption(pw)))
        if n=="ca":
            issuer=cert("Fi Parking Lab CA",key)
            write(HOME/"ca.crt",issuer.public_bytes(PEM))
            auth=(issuer,key)
        else:
            write(HOME/"update.pub",key.public_key().public_bytes(PEM,ser.PublicFormat.SubjectPublicKeyInfo))
            apply(*package(key,1,12))
    issue(auth,"broker","Fi MQTT",[ip])
    issue(auth,"cse","Fi CSE front end",[])
    issue(auth,"backend","Fi Mobius",[])
    issue(auth,"internal","fi-edge-client")
    issue(auth,"provision","fi-installer")
    for role,cn in (("esp",DEVICE),("dashboard","fi-dashboard"),("bridge","fi-nodered"),("check","fi-check"),
                    ("writer","fi-writer"),("reader","fi-reader"),("audit","fi-audit")):
        issue(auth,role,cn)
    make_crl(auth)
    broker_files(ip)
    write(HOME/"accounts.json",json.dumps({user:generate_password_hash(p[i].decode()) for user,i in [("fi_admin",2),("fi_view",3)]}))
    write(HOME/"cookie.key",secrets.token_bytes(32))
    editor=bcrypt.hashpw(p[4],bcrypt.gensalt()).decode()
    settings={"uiHost":"127.0.0.1","uiPort":1881,"flowFile":"flows.json","credentialSecret":secrets.token_hex(32),
              "adminAuth":{"type":"credentials","users":[{"username":"fi_editor","password":editor,"permissions":"*"}]},
              "externalModules":{"autoInstall":False,"palette":{"allowInstall":False},"modules":{"allowInstall":False}}}
    write(NR/"settings.js","module.exports = "+json.dumps(settings,indent=2)+"\n")
    flow=json.loads((BASE/"NodeRED/flow.json").read_text(encoding="utf8"))
    for item in flow:
        if item["type"]=="tls-config":
            role=item.pop("fi_role")
            item.update(cert=str(HOME/role/"id.crt"),key=str(HOME/role/"id.key"),ca=str(HOME/"ca.crt"))
    write(NR/"flows.json",json.dumps(flow,indent=2))
    event("System","SETUP","Private lab initialized")
    print("SETUP OK",HOME)
