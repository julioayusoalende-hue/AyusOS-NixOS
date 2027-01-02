"""Synthetic-only first successor after authenticated epoch-1 handoff.
No real release signer, user files, or external publishing authority.
"""
import base64
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import time
import stable_policy as P
import stable_index as I
import stable_files as F

LAB='987.0-STABLE'
URL='https://localhost:18443/stable'
ORIGINAL_PIN='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
PATH='config/kwinrc'

def sha(raw):return hashlib.sha256(raw).hexdigest()
def canon(obj):return F.canonical(obj)

def build(source,cat,genesis_raw,genesis_sig,signer,*,now=None):
    now=int(time.time()) if now is None else now
    source=Path(source);signer=Path(signer)
    if signer.is_symlink() or not signer.is_file() or signer.stat().st_mode&0o077:raise ValueError('private LAB signer required')
    pem=subprocess.check_output(['openssl','pkey','-in',str(signer),'-pubout'])
    if sha(pem)==ORIGINAL_PIN:raise ValueError('production signer prohibited')
    local=P.identity((source/'config/release-identity.json').read_bytes())
    if local['id']!=LAB:raise ValueError('not isolated LAB identity')
    cfg=P.channel_config((source/'config/stable-channel.json').read_bytes(),local,pem)
    if cfg['url']!=URL or cfg['autoApply'] is not False:raise ValueError('not isolated LAB channel')
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp);key=d/'public.pem';key.write_bytes(pem)
        verified=I.verify(genesis_raw,genesis_sig,key,local,state_dir=d,observed_at=now)
        genesis=verified[0]
        if genesis['edges'] or genesis['baseSequence']!=genesis['headSequence'] or genesis['major'] is not None:raise ValueError('not exact signed genesis')
        lock=P.load((source/'flake.lock').read_bytes())['nodes']['nixpkgs']['locked']
        managed=(source/'config/managed-packages.json').read_bytes();packages=P.load(managed)
        before=I.state(lock,sha(managed),sha(canon(cat)))
        if before!=genesis['base'] or before!=genesis['head']:raise ValueError('genesis/source mismatch')
        original=(source/PATH).read_bytes()
        if original.count(b'AnimationDuration=100')!=1 or cat.get(PATH)!=sha(original):raise ValueError('unexpected scalar')
        updated=original.replace(b'AnimationDuration=100',b'AnimationDuration=120');F.validate_file(PATH,updated)
        nextcat=dict(cat);nextcat[PATH]=sha(updated)
        seq=genesis['headSequence']+1
        edge=dict(schemaVersion=P.SCHEMA,product=P.PRODUCT,productRelease=LAB,channel=P.CHANNEL,approved=True,
            commit=sha(b'SYNTHETIC-EPOCH-1-FIRST-SUCCESSOR')[:40],sequence=seq,issuedAt=now-20,expiresAt=now+3600,
            transition=dict(kind='maintenance',fromNixos=local['nixosRelease'],toNixos=local['nixosRelease']),
            previous=lock,nixpkgs=lock,managed=dict(packages=packages,previousSha256=sha(managed),sha256=sha(managed)),
            source=dict(previousSha256=sha(canon(cat)),sha256=sha(canon(nextcat)),files=[dict(path=PATH,beforeSha256=sha(original),afterSha256=sha(updated),data=base64.b64encode(updated).decode())]))
        digest=sha(canon({k:edge[k] for k in ('productRelease','commit','previous','nixpkgs','managed','source')}))
        edge['validation']={de:dict(candidateSha256=digest,tests={t:dict(candidateSha256=digest,**{'pass':True},evidence=sha(('SYNTHETIC-LAB-NOT-RELEASE:'+de+':'+t).encode())) for t in P.ROUTINE_TESTS}) for de in ('kde','xfce')}
        def sign(raw):
            sig=subprocess.check_output(['openssl','dgst','-sha256','-sign',str(signer)],input=raw)
            if len(sig)!=384:raise ValueError('exact RSA3072 only')
            return sig
        edgeraw=canon(edge);edgesig=sign(edgeraw)
        index=copy.deepcopy(genesis);index.update(sequence=genesis['sequence']+1,issuedAt=now-5,expiresAt=now+3600,
            head=I.state(lock,sha(managed),sha(canon(nextcat))),headSequence=seq,
            edges=[dict(approvedAt=now-10,manifest=base64.b64encode(edgeraw).decode(),signature=base64.b64encode(edgesig).decode())])
        iraw=canon(index);isig=sign(iraw)
        proof=I.verify(iraw,isig,key,local,state_dir=d,observed_at=now)
        chosen,status=I.choose(proof,before,genesis['headSequence'],cfg['minEdgeSequence'])
        if status!='available' or chosen[1]!=edgeraw:raise ValueError('first successor not authenticated')
        seed=I.watermark(genesis,genesis_raw,None,local,cfg['minSequence'],now,applied=genesis['headSequence'])
        following=I.watermark(index,iraw,seed,local,cfg['minSequence'],now,applied=genesis['headSequence'])
        if following['knownHistory'][0]!=seed['knownHistory'][0] or len(following['knownHistory'])!=2:raise ValueError('signed prefix not retained')
        return iraw,isig,sha(edgeraw),dict(before=before,after=index['head'],sequence=seq,after_file=sha(updated))
