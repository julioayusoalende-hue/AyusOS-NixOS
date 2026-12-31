"""Inert download-only signer; invoke only after protected review."""
import json,os,subprocess,tempfile,time
from pathlib import Path
from delegation import HEX,REPO,read_json,require,schema,sha,verify_download
from trust_index import accept_index
from init_state import initialize
ROOT_PIN_ENV='AYUSOS_DOWNLOAD_ROOT_SHA256'
def check_handoff(h,manifest):
    schema(h,'schema repository release commit tree sourceNar manifestSha256 buildRun artifacts qaPassed qaTotal experimental')
    require(h['schema']=='ayusos-download-handoff-v1' and h['repository']==REPO and
            HEX(40,h['commit']) and HEX(40,h['tree']) and
            type(h['buildRun']) is int and h['buildRun']>0 and
            h['manifestSha256']==sha(manifest) and HEX(64,h['manifestSha256']),'handoff identity')
    m=read_json(manifest)
    schema(m,'purpose approved updateChannel release commit tree sourceNar images qa')
    require(m['purpose']=='download-only' and m['approved'] is False and m['updateChannel'] is None,'manifest scope')
    require(all(m[k]==h[k] for k in ('release','commit','tree','sourceNar')),'manifest/source differs')
    require(type(h['experimental']) is bool and type(h['qaPassed']) is int and type(h['qaTotal']) is int
            and 0<=h['qaPassed']<=h['qaTotal'] and h['qaTotal']>0 and
            (h['experimental'] or h['qaPassed']==h['qaTotal']),'QA policy')
    require(m['qa']==dict(passed=h['qaPassed'],total=h['qaTotal'],experimental=h['experimental']),'QA differs')
    schema(h['artifacts'],'kde xfce');schema(m['images'],'kde xfce')
    for desktop in ('kde','xfce'):
        a=h['artifacts'][desktop];i=m['images'][desktop]
        schema(a,'id bytes sha256');schema(i,'bytes sha256')
        require(type(a['id']) is int and a['id']>0 and type(a['bytes']) is int and a['bytes']>0
                and HEX(64,a['sha256']) and i==dict(bytes=a['bytes'],sha256=a['sha256']),'artifact pin')
    return m
def sign_claim(rootdir,output,private_pem,root_pin,minimum_serial,minimum_epoch,now):
    rootdir=Path(rootdir);output=Path(output)
    handoff=read_json((rootdir/'handoff.json').read_bytes()); manifest=(rootdir/'MANIFEST.json').read_bytes()
    check_handoff(handoff,manifest)
    root=(rootdir/'root.pem').read_bytes(); signer=(rootdir/'download.pem').read_bytes()
    cert=(rootdir/'delegation.json').read_bytes();certsig=(rootdir/'delegation.sig').read_bytes()
    index=(rootdir/'index.json').read_bytes();indexsig=(rootdir/'index.sig').read_bytes()
    # CI is a fresh environment: minimum counters are independently pinned
    # by reviewed protected source, never accepted from the candidate.
    with tempfile.TemporaryDirectory() as d:
        path=Path(d); state=path/'state';initialize(state)
        idx=accept_index(index,indexsig,root,root_pin,state,now,minimum_serial,minimum_epoch)
        require(idx['activeCertSha256']==sha(cert) and idx['activeSignerSha256']==sha(signer),'inactive signer')
        from delegation import verify
        verify(cert,certsig,root)
        c=read_json(cert)
        require(c['epoch']==idx['epoch'] and c['expiresAt']>=idx['expiresAt'],'cert/index mismatch')
        claim=dict(schema='ayusos-download-claim-v1',repository=REPO,role='download-only',
             epoch=idx['epoch'],release=handoff['release'],commit=handoff['commit'],
             manifestSha256=sha(manifest),issuedAt=now,expiresAt=min(now+7*86400,idx['expiresAt'],c['expiresAt']))
        body=(json.dumps(claim,sort_keys=True,separators=(',',':'))+'\n').encode()
        # Validate all signed cert and claim semantics with public-only check
        # before signing; actual verify performed after producing signature.
        schema(c,'schema repository role epoch notBefore expiresAt signerSha256')
        require(c['schema']=='ayusos-delegation-v1' and c['repository']==REPO and c['role']=='download-only'
            and c['signerSha256']==sha(signer) and type(c['notBefore']) is int and type(c['expiresAt']) is int
            and c['notBefore']<=now<claim['expiresAt'] and c['expiresAt']-c['notBefore']<=180*86400,'invalid cert')
        secret=path/'operational.key'
        fd=os.open(secret,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'wb') as f:f.write(private_pem)
        try:
            derived=subprocess.run(['openssl','pkey','-in',str(secret),'-pubout','-passin','pass:'],check=True,capture_output=True,timeout=10).stdout
            require(derived==signer,'private key not authorized')
            sig=subprocess.run(['openssl','dgst','-sha256','-sign',str(secret),'-passin','pass:'],input=body,check=True,capture_output=True,timeout=10).stdout
        finally: secret.unlink(missing_ok=True)
        verify_download(delegation=cert,delegation_sig=certsig,root_pem=root,root_pin=root_pin,signer_pem=signer,
            claim=body,claim_sig=sig,manifest=manifest,now=now,min_epoch=idx['epoch'],expected_release=handoff['release'],
            expected_commit=handoff['commit'],expected_manifest=handoff['manifestSha256'],revoked=set(idx['revoked']))
        output.mkdir(mode=0o700) # no overwrite or existing dir
        (output/'claim.json').write_bytes(body);(output/'claim.sig').write_bytes(sig)
        for name in ('MANIFEST.json','root.pem','download.pem','delegation.json','delegation.sig','index.json','index.sig'):
            (output/name).write_bytes((rootdir/name).read_bytes())
def main():
    # Environment only; never export/print credential; remove it from child env.
    secret=os.environ.pop('AYUSOS_DOWNLOAD_OPERATIONAL_PEM').encode()
    config=read_json(Path('reviewed-policy.json').read_bytes())
    schema(config,'rootPin minimumSerial minimumEpoch')
    sign_claim('reviewed-input','signed-output',secret,config['rootPin'],config['minimumSerial'],config['minimumEpoch'],int(time.time()))
    print('Download-only signature generated; no publishing performed.')
if __name__=='__main__': main()
