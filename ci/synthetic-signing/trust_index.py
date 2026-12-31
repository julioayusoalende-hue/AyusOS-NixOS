"""Authenticated download trust index; NOT an updater."""
import fcntl, json, os, stat
from pathlib import Path
from delegation import HEX,REPO,MAX_VALIDITY,read_json,require,schema,sha,verify
from update_system import atomic
MAX_COUNTER=2**63-1
def counter(n):
    return type(n) is int and 1<=n<=MAX_COUNTER
def accept_index(raw,sig,root,root_pin,state_dir,now,minimum_serial,minimum_epoch):
    require(sha(root)==root_pin,'wrong root')
    verify(raw,sig,root)
    idx=read_json(raw)
    schema(idx,'schema repository role serial epoch issuedAt expiresAt activeCertSha256 activeSignerSha256 revoked')
    require(idx['schema']=='ayusos-download-index-v1' and idx['repository']==REPO and idx['role']=='download-only','scope')
    require(counter(idx['serial']) and idx['serial']>=minimum_serial and counter(idx['epoch']) and idx['epoch']>=minimum_epoch,'counter')
    a,b=idx['issuedAt'],idx['expiresAt']
    require(type(a) is int and type(b) is int and a<=now<b and b-a<=MAX_VALIDITY,'expired')
    cert,signer=idx['activeCertSha256'],idx['activeSignerSha256']
    revoked=idx['revoked']
    require(type(revoked) is list and all(HEX(64,x) for x in revoked) and revoked==sorted(set(revoked)),'revocations')
    require((cert is None and signer is None) or (HEX(64,cert) and HEX(64,signer) and signer not in revoked),'active signer')
    # No automatic creation/reset of a trust-store after provisioning. Its
    # parent is private and exclusively administered by the verifier owner.
    state_dir=Path(state_dir)
    s=state_dir.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==0o700,'unsafe state directory')
    lock=state_dir/'lock'
    fd=os.open(lock,os.O_CREAT|os.O_NOFOLLOW|os.O_RDWR,0o600)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode) and os.fstat(fd).st_uid==os.geteuid(),'lock')
        fcntl.flock(fd,fcntl.LOCK_EX)
        path=state_dir/'state.json'
        sp=path.lstat()
        require(stat.S_ISREG(sp.st_mode) and sp.st_uid==os.geteuid() and stat.S_IMODE(sp.st_mode)==0o600,'unsafe state file')
        prev=read_json(path.read_bytes())  # missing/corrupt state fails closed
        schema(prev,'serial epoch digest cert signer revoked')
        require(type(prev['serial']) is int and type(prev['epoch']) is int and
                type(prev['revoked']) is list,'invalid state')
        require(idx['serial']>=prev['serial'] and idx['epoch']>=prev['epoch'],'rollback')
        require(set(prev['revoked'])<=set(revoked),'revocation rollback')
        if idx['serial']==prev['serial']:
            require(sha(raw)==prev['digest'],'serial conflict')
        if idx['epoch']==prev['epoch']:
            # Revocation can disable a signer in its current epoch. Never
            # replace an active certificate/key or re-enable a disabled key.
            require((cert==prev['cert'] and signer==prev['signer']) or
                    (cert is None and signer is None),'epoch conflict')
        if idx['serial']>prev['serial']:
            atomic(path,json.dumps(dict(serial=idx['serial'],epoch=idx['epoch'],digest=sha(raw),
                            cert=cert,signer=signer,revoked=revoked),sort_keys=True).encode())
        return idx
    finally:
        os.close(fd)
def verify_current_download(*, index_raw,index_sig,state_dir,minimum_serial,minimum_epoch,**kwargs):
    from delegation import verify_download
    idx=accept_index(index_raw,index_sig,kwargs['root_pem'],kwargs['root_pin'],state_dir,
                     kwargs['now'],minimum_serial,minimum_epoch)
    require(idx['activeCertSha256']==sha(kwargs['delegation']) and
            idx['activeSignerSha256']==sha(kwargs['signer_pem']),'inactive certificate/key')
    cert=read_json(kwargs['delegation'])
    require(cert['epoch']==idx['epoch'] and cert['expiresAt']>=idx['expiresAt'],'index/certificate epoch/expiry')
    verified=verify_download(**kwargs,min_epoch=idx['epoch'],revoked=set(idx['revoked']))
    # Detect a newer index accepted concurrently during claim verification.
    accept_index(index_raw,index_sig,kwargs['root_pem'],kwargs['root_pin'],state_dir,
                 kwargs['now'],minimum_serial,minimum_epoch)
    return verified
