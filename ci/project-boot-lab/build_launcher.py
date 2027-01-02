"""Packaging lab only, no keys/signing or external execution.

Generate one deterministic Python artifact from exact reviewed modules and
already signed release objects. The final artifact itself MUST be signed
with the original publisher key, independently verified before execution.
"""
import base64
import hashlib
import io
import json
from pathlib import Path
import stat
import zipfile

MODULES={"stable_policy.py","stable_files.py","stable_index.py","update_system.py",
         "project_legacy_update.py","project_migration.py","public_bridge.py",
         "project_evidence.py","project_journal.py","project_plan.py","stage_source.py",
         "native_preflight.py","effective_proof.py","profile_adapter.py","project_seed.py",
         "project_operator.py","project_operator_cli.py","prepare_main.py"}
ARTIFACTS={"bridge.json","bridge.sig","migration.json","migration.sig","archive.zip",
           "old-index.json","old-index.sig","new-index.json","new-index.sig"}
PIN="f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c"

def digest(data):return hashlib.sha256(data).hexdigest()

HEADER=r"""#!/usr/bin/env python3
# Generated AyusOS one-time project bootstrap. Verify its detached publisher
# signature from a private root-owned copy BEFORE executing any Python.
import base64, hashlib, io, os, stat, sys, tempfile, zipfile
from pathlib import Path
def run():
    if os.geteuid()!=0 or Path('/etc/ayusos/live').exists():
        raise SystemExit('Sólo sistema estable instalado.')
    key=Path('/etc/ayusos/stable-update-public.pem')
    if hashlib.sha256(key.read_bytes()).hexdigest()!=PIN:
        raise SystemExit('Clave original no coincidente.')
    launcher=Path(__file__).resolve(strict=True)
    st=launcher.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o022:
        raise SystemExit('Copia de arranque no protegida.')
    # The detached signature must be checked externally from a root-owned path.
    # This internal manifest additionally verifies all embedded object bytes.
    data=base64.b64decode(PAYLOAD,validate=True)
    if hashlib.sha256(data).hexdigest()!=PAYLOAD_SHA256:
        raise SystemExit('Paquete alterado.')
    with zipfile.ZipFile(io.BytesIO(data)) as z, tempfile.TemporaryDirectory(prefix='ayusos-project-bootstrap-') as tmp:
        root=Path(tmp); files=z.infolist()
        if len(files)!=len(MANIFEST) or set(i.filename for i in files)!=set(MANIFEST):
            raise SystemExit('Inventario del paquete incorrecto.')
        artifacts={}
        for i in files:
            name=i.filename
            if (i.is_dir() or i.file_size>128*1024*1024 or
                i.external_attr>>16!=stat.S_IFREG|0o600):
                raise SystemExit('Entrada no permitida.')
            raw=z.read(i)
            if hashlib.sha256(raw).hexdigest()!=MANIFEST[name]:
                raise SystemExit('Archivo alterado.')
            if name.startswith('modules/'):
                target=root/name.removeprefix('modules/')
                fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                with os.fdopen(fd,'wb') as f:f.write(raw)
            else:
                artifacts[name.removeprefix('artifacts/')]=raw
        # Python invoked with -I -B by the documented, authenticated launcher.
        sys.path.insert(0,str(root))
        import prepare_main
        prepare_main.main(artifacts)
if __name__=='__main__': run()
"""
def build(modules,artifacts):
    if set(modules)!=MODULES or set(artifacts)!=ARTIFACTS:raise ValueError("unexpected launcher inventory")
    for k,data in {**modules,**artifacts}.items():
        if not isinstance(data,bytes) or not 0<len(data)<=128*1024*1024:
            raise ValueError("invalid payload size")
    # Total uncompressed limit includes the original V3 archive limit and
    # small bounded metadata/modules. No arbitrary additional payloads.
    entries={**{"modules/"+k:v for k,v in modules.items()},**{"artifacts/"+k:v for k,v in artifacts.items()}}
    if sum(map(len,entries.values()))>132*1024*1024:raise ValueError("launcher payload limit")
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name,value in sorted(entries.items()):
            info=zipfile.ZipInfo(name)
            info.create_system=3;info.external_attr=(stat.S_IFREG|0o600)<<16
            z.writestr(info,value,compress_type=zipfile.ZIP_DEFLATED)
    payload=out.getvalue();manifest={k:digest(v) for k,v in sorted(entries.items())}
    return ("PIN="+repr(PIN)+"\nPAYLOAD_SHA256="+repr(digest(payload))+"\nMANIFEST="+repr(manifest)
            +"\nPAYLOAD="+repr(base64.b64encode(payload).decode("ascii"))+"\n"+HEADER).encode("utf-8")
