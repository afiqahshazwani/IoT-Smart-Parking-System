"""Build a local-only CSE from a compatible Mobius 3.0.1 installation.
No existing conf, database or keys are copied. No file in the original is edited."""
import json, os, shutil, subprocess, secrets, tempfile
from pathlib import Path
from lab import HOME, BASE, secret, write
DIR=HOME/"MobiusLab"

def prepare(src,backend):
    if DIR.exists(): raise SystemExit("MobiusLab is already set up. Do not overwrite it.")
    if json.loads((src/"package.json").read_bytes()).get("version")!="3.0.1" or not (src/"node_modules").is_dir():
        raise SystemExit("Mobius 3.0.1 is required with its dependencies already installed.")
    original=(src/"app.js").read_text(encoding="utf-8")
    needle="http.createServer(app).listen({port: usecsebaseport, agent: false}"
    other="https.createServer(options, app).listen({port: usecsebaseport, agent: false}"
    if original.count(needle)!=2 or original.count(other)!=2:
        raise SystemExit("The app.js version differs. Setup stopped without changing the source.")
    new="require('./LabTLS').create(app).listen({host:'127.0.0.1',port:usecsebaseport,agent:false}"
    modified=original.replace(needle,new).replace(other,new).replace("var cpuCount = os.cpus().length;","var cpuCount = 1;")
    opts=dict(db=backend,csebaseport="7580",superUser="Fi"+secrets.token_hex(19))
    if backend=="mysql":
        pw=secret("MySQL password for the dedicated fi_cse account on fiparklab").decode()
        if not pw: raise SystemExit("A password is required.")
        opts["dbpass"]=pw
    with tempfile.TemporaryDirectory(dir=HOME) as folder:
        stage=Path(folder)/"MobiusLab"
        stage.mkdir()
        for name in ("mobius.js","package.json","LICENSE"):
            shutil.copyfile(src/name,stage/name)
        for tree in ("mobius","tools","migrations"):
            for f in (src/tree).rglob("*"):
                if f.is_file() and f.suffix in (".js",".sql",".json") and not f.is_symlink() and f.name not in ("conf.json","conf.seal.json"):
                    out=stage/f.relative_to(src)
                    out.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(f,out)
        write(stage/"app.js",modified.replace("ip.address()","'127.0.0.1'"))
        cb=stage/"mobius/cb.js"
        write(cb,cb.read_text(encoding="utf8").replace("'http://' + ip.address()", "'https://127.0.0.1'"))
        # This deployment does not use outbound CSE MQTT subscriptions.
        sgn=stage/"mobius/sgn_man.js"
        if "mqtt.connect(MQTT_OPTIONS)" not in sgn.read_text(encoding="utf8"):
            raise SystemExit("The sgn_man version differs.")
        write(sgn,sgn.read_text(encoding="utf8").replace("mqtt.connect(MQTT_OPTIONS)", "mqtt.connect({...MQTT_OPTIONS,manualConnect:true})"))
        mysql=stage/"mobius/db/mysql.js"
        sql=mysql.read_text(encoding="utf8")
        if backend=="mysql" and ("var USER = 'root';" not in sql or "var DATABASE = 'mobiusdb';" not in sql):
            raise SystemExit("The MySQL adapter differs. Setup stopped.")
        write(mysql,sql.replace("var USER = 'root';","var USER = 'fi_cse';").replace("dflt: 'mobiusdb'","dflt: 'fiparklab'").replace("var DATABASE = 'mobiusdb';","var DATABASE = 'fiparklab';"))
        shutil.copyfile(BASE/"LabTLS.js",stage/"LabTLS.js")
        write(stage/"deps.txt",str(src/"node_modules"))
        init="""const fs=require('fs');const input=JSON.parse(fs.readFileSync(0,'utf8'));
global.usedb=input.db;
const Store=require('./tools/conf_store').ConfStore;
const conf=new Store(require('path').resolve('conf.json'));
const r=conf.create(input);if(!r.ok){throw Error('Local config refused');}"""
        subprocess.run(["node","-e",init],input=json.dumps(opts).encode(),cwd=stage,
                       env={**os.environ,"NODE_PATH":str(src/"node_modules")},check=True)
        stage.rename(DIR)
    print("READY",DIR,backend)

def start():
    config=json.loads((DIR/"conf.json").read_bytes())
    env=dict(os.environ,NODE_PATH=(DIR/"deps.txt").read_text(encoding="utf8"),MOBIUS_SQLITE_PATH=str(DIR/"mobius.db"))
    if config.get("csebaseport")!="7580" or config["db"] not in ("mysql","sqlite") or config.get("acpObserveMode","off")!="off":
        raise SystemExit("Check the lab configuration.")
    # Some upstream ACP traces include the installer origin. Keep it off screenshots.
    child=subprocess.Popen(["node","mobius.js",config["db"]],cwd=DIR,env=env,
                           stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                           encoding="utf-8",errors="replace")
    try:
        for line in child.stdout:
            for field in ("superUser","dbpass"):
                token=config.get(field)
                if isinstance(token,str) and token: line=line.replace(token,"[private]")
            print(line.rstrip(),flush=True)
        if child.wait(): raise SystemExit("Mobius stopped. Check the messages above.")
    finally:
        if child.poll() is None: child.terminate()
        child.wait()
