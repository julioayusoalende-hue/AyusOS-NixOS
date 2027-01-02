"""Synthetic signer only, for isolated VM tests. Never a release publisher.

Input consists of normalized, distinct LAB identity source trees with the
same temporary RSA3072 public key. Output is the nine byte-bound objects
consumed by the reviewed operator. No real signing keys accepted.
"""
import io
import os
import stat
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
import project_migration as PM
import public_bridge as B
import stable_files as F
import stable_index as I
import stable_policy as P

ORIGINAL_PIN='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
LAB_ID='987.0-STABLE'
LAB_URL='https://localhost:18443/stable'

def archive(source):
    out=io.BytesIO();inventory=F.snapshot(source,os.geteuid())
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,row in sorted(inventory.items()):
            info=zipfile.ZipInfo(name+('/' if row[0]=='dir' else ''))
            if row[0] not in ('dir','file'):raise ValueError('non-normalized source')
            info.create_system=3;info.external_attr=(row[1]|(stat.S_IFDIR if row[0]=='dir' else stat.S_IFREG))<<16
            z.writestr(info,b'' if row[0]=='dir' else (source/name).read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    raw=out.getvalue();actual,files=PM.archive_inventory(raw)
    if actual!=inventory:raise ValueError('archive inventory not exact')
    return raw,actual,files

def bundle(old,new,signer,*,commit,now=None):
    now=int(time.time()) if now is None else now
    old=Path(old);new=Path(new);signer=Path(signer)
    if signer.is_symlink() or not signer.is_file() or signer.stat().st_mode&0o077:raise ValueError('private LAB key required')
    pem=subprocess.check_output(['openssl','pkey','-in',str(signer),'-pubout'])
    pin=PM.sha(pem)
    if pin==ORIGINAL_PIN:raise ValueError('original production signing prohibited')
    local=P.identity((old/'config/release-identity.json').read_bytes())
    if local['id']!=LAB_ID:raise ValueError('not the isolated LAB identity')
    cfg=P.channel_config((old/'config/stable-channel.json').read_bytes(),local,pem)
    if cfg['url']!=LAB_URL or cfg['autoApply'] is not False:raise ValueError('not isolated LAB channel')
    _,oldinv,oldfiles=archive(old);z,newinv,newfiles=archive(new)
    for k in PM.PROTECTED:
        if oldinv.get(k)!=newinv.get(k) or k not in oldinv:raise ValueError('protected file changed: '+k)
    if oldfiles['config/stable-public.pem']!=pem:raise ValueError('lab signer not bound')
    oldcat=PM.catalogue(oldinv,oldfiles);newcat=PM.catalogue(newinv,newfiles)
    lock=P.load(oldfiles['flake.lock'])['nodes']['nixpkgs']['locked']
    oldstate=I.state(lock,PM.sha(oldfiles['config/managed-packages.json']),oldcat)
    newstate={**oldstate,'sourceSha256':newcat}
    def genesis(state,sequence):
        return dict(schemaVersion=4,product='AyusOS-NixOS',channel='STABLE',productRelease=LAB_ID,
           sequence=sequence,issuedAt=now-5,expiresAt=now+86400,base=state,head=state,
           baseSequence=0,headSequence=0,edges=[],major=None)
    def signed(obj):
        raw=PM.canonical(obj)
        sig=subprocess.check_output(['openssl','dgst','-sha256','-sign',str(signer)],input=raw)
        if len(sig)!=384:raise ValueError('LAB RSA3072 required')
        return raw,sig
    oldraw,oldsig=signed(genesis(oldstate,1));newraw,newsig=signed(genesis(newstate,2))
    m=dict(schemaVersion=1,kind='project-migration-v1',product='AyusOS-NixOS',channel='STABLE',
       productRelease=LAB_ID,nixosRelease=local['nixosRelease'],sequence=1,issuedAt=now-5,expiresAt=now+86400,
       approved=True,commit=commit,previousSourceSha256=PM.sha(PM.canonical(oldinv)),targetSourceSha256=PM.sha(PM.canonical(newinv)),
       previousCatalogueSha256=oldcat,targetCatalogueSha256=newcat,archiveSha256=PM.sha(z),archiveBytes=len(z),protocolFrom=4,protocolTo=4,
       edgeWatermark={'sequence':0,'sha256':B.GENESIS_EDGE},indexWatermark={'sequence':1,'sha256':PM.sha(oldraw)})
    estimate=PM.sha(PM.canonical(m))
    # These are explicit synthetic fixtures to test how a signed plan is
    # consumed; not assertions that real product validation has passed.
    m['validation']={de:{gate:dict(candidateSha256=estimate,evidence=PM.sha(('SYNTHETIC_LAB_NOT_RELEASE:'+de+':'+gate).encode()),**{'pass':True}) for gate in PM.GATES} for de in ('kde','xfce')}
    mraw,msig=signed(m)
    b=dict(schemaVersion=3,kind='project-public-epoch-v3',product='AyusOS-NixOS',productRelease=LAB_ID,channel='STABLE',
       migrationSha256=PM.sha(mraw),projectSequence=1,fromEpoch=0,toEpoch=1,oldIndexSha256=PM.sha(oldraw),newIndexSha256=PM.sha(newraw),appliedSequence=0,
       oldState=oldstate,newState=newstate,issuedAt=now-5,expiresAt=now+86400)
    braw,bsig=signed(b)
    result={'bridge.json':braw,'bridge.sig':bsig,'migration.json':mraw,'migration.sig':msig,'archive.zip':z,
       'old-index.json':oldraw,'old-index.sig':oldsig,'new-index.json':newraw,'new-index.sig':newsig}
    proof=B.verify_public(braw,bsig,pem,migration_raw=mraw,migration_sig=msig,archive=z,old_index=oldraw,old_signature=oldsig,
       new_index=newraw,new_signature=newsig,local=local,old_inventory=oldinv,old_catalogue=oldcat,local_state=oldstate,
       local_index_raw=None,local_edge_raw=None,applied_raw=None,project_sequence=0,previous_epoch=0,now=now,explicit_consent=True,pin=pin)
    if proof['newEpoch']['epoch']!=1:raise ValueError('unexpected bridge')
    return result
