// The lab binding accepts only the provisioning tool and the authenticated CSE front end.
const fs=require("fs"), path=require("path"), https=require("https"), crypto=require("crypto");
const load=f=>fs.readFileSync(path.join(__dirname,"..",f));
const pin=role=>new crypto.X509Certificate(load(role+"/id.crt")).fingerprint256;
const installer=pin("provision"), gateway=pin("internal");
const allowed=new Set(["CFiBridge01","CFiRead01","CFiAudit01"]);
exports.create=app=>https.createServer({
    key:load("backend/id.key"),cert:load("backend/id.crt"),ca:load("ca.crt"),
    requestCert:true,rejectUnauthorized:true,minVersion:"TLSv1.2"
},(req,res)=>{
    const peer=req.socket.getPeerCertificate().fingerprint256;
    const path=req.url;
    const ok=peer===gateway && allowed.has(req.headers["x-m2m-origin"]) &&
        (path==="/Mobius/FiParking01/telemetry" || path==="/Mobius/FiParking01/telemetry/la") &&
        (req.method==="POST" || req.method==="GET");
    if (!req.socket.authorized || (peer!==installer && !ok)) {
        res.writeHead(403);return res.end();
    }
    app(req,res);
});
