"""INERT laboratory only: delegated download signature verifier; no updater."""
import hashlib, json, re, subprocess, tempfile
from pathlib import Path
from update_system import unique_object, verify_release

REPO = "julioayusoalende-hue/AyusOS-NixOS"
MAX_VALIDITY = 180*86400
HEX = lambda n,s: isinstance(s,str) and re.fullmatch('[0-9a-f]{%d}'%n,s) is not None
def sha(data): return hashlib.sha256(data).hexdigest()
def require(ok, message):
    if not ok: raise ValueError(message)
def read_json(raw):
    require(0 < len(raw) <= 256*1024,"size")
    return json.loads(raw, object_pairs_hook=unique_object)
def verify(raw,sig,pem):
    require(len(sig)==384,"signature size")
    with tempfile.TemporaryDirectory() as d:
        key=Path(d)/'public.pem'; signature=Path(d)/'signature'
        key.write_bytes(pem); signature.write_bytes(sig)
        subprocess.run(['openssl','dgst','-sha256','-verify',str(key),'-signature',str(signature)],
                       input=raw,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def schema(obj, names):
    require(type(obj) is dict and set(obj)==set(names.split()),"schema")
def verify_download(*,delegation,delegation_sig,root_pem,root_pin,signer_pem,claim,claim_sig,manifest,
                    now,min_epoch,expected_release,expected_commit,expected_manifest,revoked):
    # All expected values and revoked/epoch policy are local trusted inputs,
    # never accepted from the download server or the operational signer.
    require(sha(root_pem)==root_pin,"wrong root")
    verify(delegation,delegation_sig,root_pem)
    cert=read_json(delegation)
    schema(cert,"schema repository role epoch notBefore expiresAt signerSha256")
    require(cert['schema']=="ayusos-delegation-v1" and cert['repository']==REPO and
            cert['role']=="download-only","delegation scope")
    require(type(cert['epoch']) is int and cert['epoch']>=min_epoch,"epoch rollback")
    a,b=cert['notBefore'],cert['expiresAt']
    require(type(a) is int and type(b) is int and a<=now<b and b-a<=MAX_VALIDITY,"delegation expired")
    require(cert['signerSha256']==sha(signer_pem) and cert['signerSha256'] not in revoked,"signer revoked or unpinned")
    verify(claim,claim_sig,signer_pem)
    m=read_json(claim)
    schema(m,"schema repository role epoch release commit manifestSha256 issuedAt expiresAt")
    require(m['schema']=="ayusos-download-claim-v1" and m['repository']==REPO and
            m['role']=="download-only" and m['epoch']==cert['epoch'],"claim scope")
    a1,b1=m['issuedAt'],m['expiresAt']
    require(type(a1) is int and type(b1) is int and a<=a1<=now<b1<=b and b1-a1<=7*86400,"claim validity")
    require(m['release']==expected_release and m['commit']==expected_commit and HEX(40,m['commit']),"candidate")
    require(m['manifestSha256']==expected_manifest==sha(manifest) and HEX(64,expected_manifest),"manifest hash")
    content=read_json(manifest)
    require(content.get('purpose')=="download-only" and content.get('approved') is False and
            content.get('updateChannel') is None and content.get('release')==expected_release and
            content.get('commit')==expected_commit,"not a download manifest")
    return True
