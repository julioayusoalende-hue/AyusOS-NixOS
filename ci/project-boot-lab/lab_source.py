"""Exactly scoped test identity adaptations. Disposable trees only.
This fixture refuses nonexact original bytes and has no production CLI.
"""
from pathlib import Path
import hashlib

PROD='1.0-STABLE';LAB='987.0-STABLE'
URL='https://raw.githubusercontent.com/julioayusoalende-hue/AyusOS-NixOS/stable-channel'
LAB_URL='https://localhost:18443/stable'
PIN='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'

def adapt(root,pem,*,candidate):
    root=Path(root);key=hashlib.sha256(pem).hexdigest()
    if key==PIN:raise ValueError('production key prohibited')
    pub=root/'config/stable-public.pem'
    if hashlib.sha256(pub.read_bytes()).hexdigest()!=PIN:raise ValueError('expected original key bytes')
    replacements={
      'config/release-identity.json':[(PROD,LAB,1)],
      'config/stable-channel.json':[(PROD,LAB,1),(URL,LAB_URL,1),(PIN,key,1),('"autoApply":true','"autoApply":false',1)],
      'scripts/stable_update.py':[(URL,LAB_URL,1),(PIN,key,1)],
      'modules/maintenance.nix':[(PROD,LAB,1 if candidate else 5),(URL,LAB_URL,1),(PIN,key,1)],
      'modules/common.nix':[(PROD,LAB,1)],
    }
    if candidate:replacements.update({
      'scripts/project_legacy_update.py':[(URL,LAB_URL,1),(PIN,key,1)],
      'scripts/project_migration.py':[(PIN,key,1)],
      'scripts/project_seed.py':[(PROD,LAB,1)],
      'scripts/epoch_runtime.py':[(URL,LAB_URL,1),(PROD,LAB,1)]})
    changes={}
    # Validate all substitutions before mutating any fixture bytes.
    for rel,subs in replacements.items():
        path=root/rel;before=path.read_bytes();after=before
        for a,b,n in subs:
            a,b=a.encode(),b.encode()
            if after.count(a)!=n:raise ValueError('source fixture mismatch '+rel)
            after=after.replace(a,b)
        changes[path]=(before,after)
    changes[pub]=(pub.read_bytes(),pem)
    for path,(_,data) in changes.items():path.write_bytes(data)
    return {str(path.relative_to(root)):{'before':hashlib.sha256(before).hexdigest(),'after':hashlib.sha256(after).hexdigest()} for path,(before,after) in changes.items()}
