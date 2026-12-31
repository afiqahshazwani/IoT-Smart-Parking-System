"""Fi Smart Parking lab. Run each command in its own terminal as directed."""
import argparse, os, sys, secrets, shutil, subprocess, socket, ssl, threading, time, json, sqlite3
from pathlib import Path
import lab, cse
from lab import HOME, BASE, BR, NR, CA, DB, event
from paho.mqtt import client as mqtt

def exe(name):
    f=shutil.which(name)
    if not f and os.name=="nt" and name=="mosquitto":
        f=Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"mosquitto/mosquitto.exe"
    if not f or not Path(f).is_file(): raise SystemExit("Could not find "+name)
    return str(f)

def broker():
    print("Mosquitto • 8883 • Press Ctrl+C to stop",flush=True)
    p=subprocess.Popen([exe("mosquitto"),"-c","mosquitto.conf"],cwd=BR,
                       stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors="replace")
    try:
        for line in p.stdout:
            low=line.lower()
            if "denied publish" in low or "denied subscribe" in low:
                event("Mosquitto","MQTT_ACL_DENIED","Access refused by broker")
            elif any(x in low for x in ["openssl error","handshake failed","certificate revoked","certificate required","peer did not return a certificate"]):
                event("Mosquitto","MQTT_TLS_ERROR","TLS handshake error. Check broker log.")
            if not any(x in low for x in ("received publish","sending publish","pingreq","pingresp")):
                print(line.strip(),flush=True)
        if p.wait()!=0: raise SystemExit("The broker stopped. Check the messages above.")
    finally:
        if p.poll() is None: p.terminate()
        p.wait()

def test_mqtt(kind):
    # A single local conformance check. Fixed loopback and a non-operational test topic.
    answers=[]
    done=threading.Event()
    c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id="fi-verify-"+secrets.token_hex(3),protocol=mqtt.MQTTv5,reconnect_on_failure=False)
    c.tls_set_context(cse.context(None if kind=="no-cert" else "check"))
    def connect(cl,u,flags,rc,props):
        if rc.is_failure or kind=="no-cert": answers.append(("connect",rc.value)); done.set()
        elif kind=="acl": cl.publish("fi/lab/permission-check","test",qos=1)
        elif kind=="read": cl.subscribe(lab.TOPIC)
        else: answers.append(("connect",0)); done.set()
    def ack(cl,u,mid,rc,props):
        answers.append(("publish",rc.value)); done.set()
    def reading(cl,u,msg):
        from validation import check
        try:
            data=json.loads(msg.payload)
            check(data,True)
            if not msg.retain:
                answers.append(("data",data["ts"]))
                print(data)
                done.set()
        except (ValueError,TypeError): pass
    def disconnected(cl,u,f,rc,p): done.set()
    c.on_connect,c.on_publish,c.on_message,c.on_disconnect=connect,ack,reading,disconnected
    try:
        c.connect("127.0.0.1",8883,15)
        c.loop_start()
        done.wait(12)
    except ssl.SSLCertVerificationError:
        raise SystemExit("Invalid broker certificate. Check the CA, date and subject alternative name (SAN).")
    except ssl.SSLError as ex:
        if kind!="no-cert": raise
        print("TLS",ex.reason)
    finally:
        c.disconnect(); c.loop_stop()
    print(kind,answers,flush=True)
    if kind=="no-cert":
        if answers: raise SystemExit("Check the configuration. The broker returned an MQTT response.")
        print("No CONNACK received. Record a PASS only if the Mosquitto log confirms certificate rejection and the check command succeeds.")
    elif kind=="acl" and answers!=[("publish",135)]:
        raise SystemExit("Expected PUBACK 135 (Not authorized). Check the broker log. A timeout alone is inconclusive.")
    elif kind in ("check","read") and (not answers or (kind=="check" and answers!=[("connect",0)])):
        raise SystemExit("Check failed. Check the broker or ESP32.")

def sign(ver,seconds):
    key=lab.ser.load_pem_private_key((CA/"update.key").read_bytes(),lab.secret("Signing key passphrase"))
    lab.package(key,ver,seconds)

def change(command):
    if input("Have you stopped the test broker? Type "+command.upper()+" to confirm > ")!=command.upper(): return
    if command=="revoke":
        if lab.device_revoked(): raise SystemExit("The certificate has already been revoked.")
        serial=lab.current_leaf().serial_number
        lab.make_crl(lab.readca(),serial)
        event("System","CERT_REVOKED","ESP32 serial "+hex(serial))
        print("Revoked",hex(serial),"• Start the broker to verify revocation.")
    else:
        if not lab.device_revoked(): raise SystemExit("The previous certificate has not been revoked yet.")
        lab.issue(lab.readca(),"esp",lab.DEVICE)
        lab.sketch()
        event("System","CERT_RENEWED","ESP32 serial "+hex(lab.current_leaf().serial_number))
        print("New certificate issued. Upload the sketch again. Serial number",hex(lab.current_leaf().serial_number))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("task",choices="setup status selftest broker check read dashboard node prepare mobius provision edge latest no-cert acl denied sign tamper-test apply revoke renew ip crl evidence inventory retention".split())
    p.add_argument("params",nargs="*")
    arg=p.parse_args()
    a,par=arg.task,arg.params
    if a=="setup":
        if not sys.stdin.isatty(): raise SystemExit("Use an interactive terminal.")
        lab.setup(input("Laptop Wi-Fi IP address > ").strip())
        return
    if not (HOME/"ip.txt").exists(): raise SystemExit("Run setup first.")
    if a in ("no-cert","acl","denied","check","latest","read","apply","tamper-test"):
        from evidence import utc
        start=time.time()
        print("START",a,utc(start),flush=True)
        event("Test","TEST_START"," ".join([a]+([str(int(par[0]))] if a=="apply" and par else [])))
    if a=="selftest":
        import verify_local
    elif a=="status":
        print("Folder",HOME,"\nIP", (HOME/"ip.txt").read_text(), "\nConfig",lab.active())
        print("ESP serial",hex(lab.current_leaf().serial_number),"revoked",lab.device_revoked())
        print("Expiry",lab.current_leaf().not_valid_after_utc)
        print("CRL next update",lab.x509.load_pem_x509_crl((BR/"revoked.pem").read_bytes()).next_update_utc)
    elif a=="ip":
        ip=lab.ipv4(input("New laptop IP address > "))
        lab.issue(lab.readca(),"broker","Fi MQTT",[ip])
        lab.broker_files(ip)
        print("Update the firewall rule and upload the sketch again.")
    elif a=="crl": lab.make_crl(lab.readca())
    elif a=="broker": broker()
    elif a in ("check","read","no-cert","acl"): test_mqtt(a)
    elif a=="dashboard":
        from Dashboard.app import run
        run()
    elif a=="node":
        subprocess.run([exe("node-red.cmd" if os.name=="nt" else "node-red"),"--userDir",str(NR),"--settings",str(NR/"settings.js")],cwd=NR,check=True)
    elif a=="prepare":
        import runtime
        if len(par)!=2 or par[1] not in ("mysql","sqlite"): p.error("prepare MOBIUS_FOLDER mysql|sqlite")
        runtime.prepare(Path(par[0]).resolve(),par[1])
    elif a=="mobius":
        import runtime
        runtime.start()
    elif a=="provision": cse.provision()
    elif a=="edge": cse.serve()
    elif a=="denied": cse.test("audit")
    elif a=="latest": cse.test("reader")
    elif a=="sign":
        if len(par)!=2: p.error("sign VERSION STALE_SECONDS")
        sign(int(par[0]),int(par[1]))
    elif a=="tamper-test":
        folder=HOME/"updates"/"1"
        original=(folder/"policy.json").read_bytes()
        sig=(folder/"policy.sig").read_bytes()
        lab.verify(original,sig)
        try: lab.verify(original+b" ",sig)
        except ValueError: print("PASS. The modified copy was rejected. The original file is unchanged.")
        else: raise SystemExit("FAIL. Check the signature.")
    elif a=="apply":
        if len(par)!=1: p.error("apply VERSION")
        d=HOME/"updates"/str(int(par[0]))
        try:
            lab.apply((d/"policy.json").read_bytes(),(d/"policy.sig").read_bytes())
        except ValueError:
            event("System","CONFIG_REFUSED","Policy refused. Requested v"+d.name)
            raise
        event("System","CONFIG_APPLIED","New policy v"+d.name)
    elif a in ("revoke","renew"): change(a)
    elif a=="evidence":
        import evidence
        evidence.export()
    elif a=="inventory":
        import evidence
        evidence.inventory()
    elif a=="retention":
        import evidence
        evidence.retention()
if __name__=="__main__":
    try: main()
    except KeyboardInterrupt: pass
    except (ValueError,OSError,sqlite3.Error) as ex: raise SystemExit("STOP: "+str(ex))
