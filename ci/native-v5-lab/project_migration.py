"""Inert protocol prototype: no CLI, extraction, Nix build or mutation."""
import hashlib
import io
import json
import re
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path

PIN = "f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c"
ROOTS = {"assets", "config", "docs", "installer", "iso", "modules", "packages", "scripts", "tests", "LICENSES"}
ROOT_FILES = {"flake.nix", "flake.lock", "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md", ".gitignore", ".github"}
PROTECTED = {"flake.lock", "config/stable-public.pem", "config/stable-channel.json",
             "config/release-identity.json", "config/testing-channel.json", "config/managed-packages.json"}
GATES = {"build-closure", "desktop-session", "branding-defaults", "network-printing", "package-launchers",
         "signed-maintenance", "signature-replay", "rollback-generation", "interrupted-update",
         "maintenance-guards", "preserve-user", "project-updater-migration", "old-profile-recovery",
         "watermark-continuity", "effective-trust", "protocol-compatibility"}
FIELDS = {"schemaVersion", "kind", "product", "channel", "productRelease", "nixosRelease",
          "sequence", "issuedAt", "expiresAt", "approved", "commit", "previousSourceSha256",
          "targetSourceSha256", "previousCatalogueSha256", "targetCatalogueSha256", "archiveSha256",
          "archiveBytes", "protocolFrom", "protocolTo", "edgeWatermark", "indexWatermark", "validation"}
LIMIT = 128 * 1024 * 1024
ENTRIES = 8192

def sha(raw): return hashlib.sha256(raw).hexdigest()
def canonical(value): return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
def digest(value): return isinstance(value,str) and re.fullmatch(r"[a-f0-9]{64}",value) is not None
def check(ok, what):
    if not ok: raise ValueError(what)
def unique(pairs):
    out={}
    for key,value in pairs:
        check(key not in out,"duplicate JSON key")
        out[key]=value
    return out
def load(raw): return json.loads(raw, object_pairs_hook=unique)
def path_valid(name):
    parts=name.split("/")
    return (len(name)<=240 and all(re.fullmatch(r"[A-Za-z0-9_.+ -]+",p) and p not in (".","..") for p in parts)
            and (parts[0] in ROOTS or (parts[0] in ROOT_FILES and (len(parts)==1 or parts[0]==".github"))))

def archive_inventory(raw):
    """Fully authenticate file entries before any possible extraction. No links or special files."""
    check(0<len(raw)<=LIMIT,"archive size")
    result={}; payload={}; total=0
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist()
        check(0<len(infos)<=ENTRIES and not z.comment,"archive inventory size")
        for entry in infos:
            name=entry.filename.removesuffix("/")
            check(entry.orig_filename==entry.filename and path_valid(name) and name not in result,"archive name")
            check(entry.create_system==3 and entry.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)
                  and not entry.flag_bits & 1 and not entry.extra and not entry.comment,"archive metadata")
            mode=entry.external_attr>>16
            if entry.is_dir():
                check(mode==stat.S_IFDIR|0o755 and entry.file_size==0,"directory mode")
                result[name]=["dir",0o755]
            else:
                check(mode in (stat.S_IFREG|0o644,stat.S_IFREG|0o755),"nonregular or unsafe file mode")
                total+=entry.file_size
                check(0<=entry.file_size<=LIMIT and total<=LIMIT,"archive expanded size")
                with z.open(entry) as stream:
                    data=stream.read(entry.file_size+1)
                check(len(data)==entry.file_size,"archive file length")
                payload[name]=data
                result[name]=["file",stat.S_IMODE(mode),sha(data)]
        for name in result:
            parts=name.split("/")
            for n in range(1,len(parts)):
                check(result.get("/".join(parts[:n]))==["dir",0o755],"missing or conflicting parent")
    return result,payload

def catalogue(inv,payload):
    names=load(payload["config/stable-source-paths.json"])
    check(isinstance(names,list) and names and all(isinstance(n,str) for n in names)
          and names==sorted(set(names)),"catalogue path list")
    result={}
    for name in names:
        check(name in payload and name.split("/")[0] in {"assets","config","modules","packages","scripts"}
              and path_valid(name) and inv[name][0]=="file","catalogue path")
        result[name]=inv[name][2]
    return sha(canonical(result))

def verify_signature(raw, sig, pem, *, expected_pin=PIN):
    check(0<len(raw)<=512*1024 and len(pem)<=16384 and sha(pem)==expected_pin,"original key pin")
    with tempfile.TemporaryDirectory() as work:
        key=Path(work)/"key"; key.write_bytes(pem)
        s=Path(work)/"sig";s.write_bytes(sig)
        text=subprocess.run(["openssl","rsa","-pubin","-in",key,"-text","-noout"],capture_output=True,check=True)
        match=re.fullmatch(rb"Public-Key: \((2048|3072) bit\)",text.stdout.splitlines()[0])
        check(match is not None and len(sig)==int(match[1])//8
              and (expected_pin!=PIN or int(match[1])==3072),"signature modulus length")
        subprocess.run(["openssl","dgst","-sha256","-verify",key,"-signature",s],input=raw,capture_output=True,check=True)

def verify(raw,sig,pem,archive,*,local,old_inventory,old_catalogue,watermarks,now,explicit_consent,expected_pin=PIN):
    # The caller is the future trusted immutable operator, never archive code.
    # This prototype has no production caller, and synthetic expected_pin is
    # allowed solely for independent tests. It does NOT perform authority.
    verify_signature(raw,sig,pem,expected_pin=expected_pin)
    m=load(raw)
    check(isinstance(m,dict) and set(m)==FIELDS,"manifest fields")
    check((m["schemaVersion"],m["kind"],m["product"],m["channel"],m["approved"])==(1,"project-migration-v1","AyusOS-NixOS","STABLE",True)
          and type(m["schemaVersion"]) is int and m["approved"] is True,"identity")
    check((m["productRelease"],m["nixosRelease"])==(local["productRelease"],local["nixosRelease"])
          and m["protocolFrom"]==m["protocolTo"]==local["protocol"]==4,"protocol or release change")
    def watermark(value):
        return (isinstance(value,dict) and set(value)=={"sequence","sha256"}
                and type(value["sequence"]) is int and 0<=value["sequence"]<2**53
                and digest(value["sha256"]))
    check(type(m["sequence"]) is int and type(watermarks["project"]) is int
          and 0<=watermarks["project"]<m["sequence"]<2**53
          and watermark(m["edgeWatermark"]) and watermark(m["indexWatermark"])
          and m["edgeWatermark"]==watermarks["edge"] and m["indexWatermark"]==watermarks["index"],"watermark")
    check(type(now) is int and all(type(m[k]) is int for k in ("issuedAt","expiresAt"))
          and m["issuedAt"]<=now<m["expiresAt"] and 0<m["expiresAt"]-m["issuedAt"]<=604800,"freshness")
    check(explicit_consent is True,"explicit code-class consent")
    check(isinstance(m["commit"],str) and re.fullmatch(r"[a-f0-9]{40}",m["commit"]) is not None,"commit")
    check(all(digest(m[k]) for k in ("previousSourceSha256","targetSourceSha256","previousCatalogueSha256",
                                  "targetCatalogueSha256","archiveSha256")),"digest schema")
    check(m["previousSourceSha256"]==sha(canonical(old_inventory)) and m["previousCatalogueSha256"]==old_catalogue,
          "local source or catalogue changed")
    check(type(m["archiveBytes"]) is int and m["archiveBytes"]==len(archive) and m["archiveSha256"]==sha(archive),"archive binding")
    inv,payload=archive_inventory(archive)
    check(m["targetSourceSha256"]==sha(canonical(inv)) and m["targetCatalogueSha256"]==catalogue(inv,payload)
          and m["previousSourceSha256"]!=m["targetSourceSha256"],"target binding")
    for path in PROTECTED:
        check(path in old_inventory and inv.get(path)==old_inventory[path],"protected source changed")
    # Infrastructure/meta-files have no place in an installed code migration.
    for path in set(old_inventory)|set(inv):
        if path.startswith(".") or path.split("/")[0] not in ROOTS|ROOT_FILES:
            check(inv.get(path)==old_inventory.get(path),"nonproduct path changed")
    check(isinstance(m["validation"],dict) and set(m["validation"])=={"kde","xfce"},"desktop gates")
    candidate=sha(canonical({k:m[k] for k in FIELDS-{"validation"}}))
    for gates in m["validation"].values():
        check(isinstance(gates,dict) and set(gates)==GATES,"required gates")
        for result in gates.values():
            check(isinstance(result,dict) and set(result)=={"candidateSha256","evidence","pass"}
                  and result["candidateSha256"]==candidate and digest(result["evidence"]) and result["pass"] is True,
                  "gate evidence bound to wrong candidate")
    return m,inv
