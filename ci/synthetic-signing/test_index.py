import json,tempfile,subprocess,time
from pathlib import Path
from init_state import initialize
from trust_index import accept_index,verify_current_download
from delegation import sha,REPO
from test_lab import raw
def run():
  n=int(time.time())
  with tempfile.TemporaryDirectory() as d:
    p=Path(d); state=p/'state'; initialize(state)
    def key(name):
      priv=p/(name+'.private'); pub=p/(name+'.public')
      subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072','-out',str(priv)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
      subprocess.run(['openssl','pkey','-in',str(priv),'-pubout','-out',str(pub)],check=True);return priv,pub
    root,rpub=key('root'); op,opub=key('op'); nextk,nextpub=key('next')
    def sign(v,k):return subprocess.run(['openssl','dgst','-sha256','-sign',str(k)],input=v,check=True,capture_output=True).stdout
    cert=dict(schema='ayusos-delegation-v1',repository=REPO,role='download-only',epoch=2,notBefore=n-10,expiresAt=n+1000,signerSha256=sha(opub.read_bytes()))
    idx=dict(schema='ayusos-download-index-v1',repository=REPO,role='download-only',serial=7,epoch=2,issuedAt=n-5,expiresAt=n+500,activeCertSha256=sha(raw(cert)),activeSignerSha256=sha(opub.read_bytes()),revoked=[])
    def accept(x,sig=None,when=n):
      b=raw(x);return accept_index(b,sign(b,root) if sig is None else sig,rpub.read_bytes(),sha(rpub.read_bytes()),state,when,7,2)
    def negative(name,fn):
      before=(state/'state.json').read_bytes() if (state/'state.json').exists() else None
      try: fn()
      except (ValueError,TypeError,KeyError,OSError,subprocess.CalledProcessError): pass
      else: raise AssertionError(name)
      after=(state/'state.json').read_bytes() if (state/'state.json').exists() else None
      assert after==before,name+' changed state'
      print(name,'PASS')
    accept(idx); print('initial signed index PASS');accept(idx);print('idempotent index PASS')
    negative('tampered index signature',lambda:accept(dict(idx,serial=8),sign(raw(idx),root)))
    negative('lower serial',lambda:accept(dict(idx,serial=6)))
    negative('same serial conflict',lambda:accept(dict(idx,expiresAt=n+400)))
    negative('lower epoch',lambda:accept(dict(idx,serial=8,epoch=1)))
    negative('same epoch changed cert',lambda:accept(dict(idx,serial=8,activeCertSha256='b'*64)))
    negative('expired index',lambda:accept(dict(idx,serial=8,expiresAt=n-1)))
    negative('future index',lambda:accept(dict(idx,serial=8,issuedAt=n+1)))
    cert2=dict(cert,epoch=3,signerSha256=sha(nextpub.read_bytes()))
    idx2=dict(idx,serial=8,epoch=3,activeCertSha256=sha(raw(cert2)),activeSignerSha256=sha(nextpub.read_bytes()),revoked=[sha(opub.read_bytes())])
    accept(idx2);print('rotated and revoked old signer PASS')
    negative('old signed index replay',lambda:accept(idx))
    negative('remove prior revocation',lambda:accept(dict(idx2,serial=9,revoked=[])))
    release='RC-LAB'; commit='a'*40
    manifest=raw(dict(purpose='download-only',approved=False,updateChannel=None,release=release,commit=commit))
    claim=dict(schema='ayusos-download-claim-v1',repository=REPO,role='download-only',epoch=3,release=release,commit=commit,manifestSha256=sha(manifest),issuedAt=n-5,expiresAt=n+300)
    def full(c=cert2,m=claim,key=nextk,pub=nextpub,index=idx2):
      return verify_current_download(index_raw=raw(index),index_sig=sign(raw(index),root),state_dir=state,minimum_serial=7,minimum_epoch=2,
        delegation=raw(c),delegation_sig=sign(raw(c),root),root_pem=rpub.read_bytes(),root_pin=sha(rpub.read_bytes()),signer_pem=pub.read_bytes(),claim=raw(m),claim_sig=sign(raw(m),key),manifest=manifest,now=n,expected_release=release,expected_commit=commit,expected_manifest=sha(manifest))
    assert full();print('rotated actual download accepted PASS')
    negative('revoked old certificate',lambda:full(cert,dict(claim,epoch=2),op,opub))
    disabled=dict(idx2,serial=9,activeCertSha256=None,activeSignerSha256=None,revoked=sorted([sha(opub.read_bytes()),sha(nextpub.read_bytes())]))
    # Accept signed revocation separately, before any claim. This state must persist.
    accept(disabled);print('disable all signers PASS')
    negative('disabled rejects old claim',lambda:full(index=disabled))
    negative('same epoch reenable',lambda:accept(dict(idx2,serial=10,revoked=disabled['revoked'])))
    (state/'state.json').unlink()
    negative('missing state fail closed',lambda:accept(dict(disabled,serial=10)))
    try: initialize(state)
    except FileExistsError:print('no silent state reset PASS')
    else: raise AssertionError('reset')
if __name__=='__main__': run()
