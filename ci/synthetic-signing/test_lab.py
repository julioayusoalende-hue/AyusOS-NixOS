import copy,json,tempfile,subprocess,time
from pathlib import Path
from delegation import verify_download, sha, REPO, verify_release
from update_system import MAX_AGE
def raw(x):return (json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()
def run():
  n=int(time.time())
  with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    def key(name):
      priv=p/(name+'.private'); pub=p/(name+'.public')
      subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072','-out',str(priv)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
      subprocess.run(['openssl','pkey','-in',str(priv),'-pubout','-out',str(pub)],check=True)
      return priv,pub
    root,rpub=key('synthetic-root'); op,opub=key('synthetic-download')
    def sign(v,k):
      return subprocess.run(['openssl','dgst','-sha256','-sign',str(k)],input=v,check=True,capture_output=True).stdout
    release='RC-LAB'; commit='a'*40
    manifest=raw(dict(purpose='download-only',approved=False,updateChannel=None,release=release,commit=commit))
    cert=dict(schema='ayusos-delegation-v1',repository=REPO,role='download-only',epoch=2,notBefore=n-10,expiresAt=n+1000,signerSha256=sha(opub.read_bytes()))
    claim=dict(schema='ayusos-download-claim-v1',repository=REPO,role='download-only',epoch=2,release=release,commit=commit,manifestSha256=sha(manifest),issuedAt=n-5,expiresAt=n+500)
    def args(c=cert,m=claim,body=manifest):
      return dict(delegation=raw(c),delegation_sig=sign(raw(c),root),root_pem=rpub.read_bytes(),root_pin=sha(rpub.read_bytes()),signer_pem=opub.read_bytes(),claim=raw(m),claim_sig=sign(raw(m),op),manifest=body,now=n,min_epoch=2,expected_release=release,expected_commit=commit,expected_manifest=sha(body),revoked=set())
    def test(name,a,ok):
      try: verify_download(**a); actual=True
      except (ValueError,TypeError,KeyError,subprocess.CalledProcessError): actual=False
      assert actual==ok,name
      print(name,'PASS')
    test('valid',args(),True)
    test('wrong-root-pin',dict(args(),root_pin='0'*64),False)
    test('old-epoch',dict(args(),min_epoch=3),False)
    test('revocation',dict(args(),revoked={sha(opub.read_bytes())}),False)
    test('wrong-release',dict(args(),expected_release='RC-OTHER'),False)
    test('wrong-commit',dict(args(),expected_commit='b'*40),False)
    test('wrong-manifest-hash',dict(args(),manifest=b'changed'),False)
    test('bad-signature',dict(args(),claim_sig=b'x'*384),False)
    test('expired',args(dict(cert,expiresAt=n-1)),False)
    test('wrong-role',args(dict(cert,role='update-approval')),False)
    test('wrong-repository',args(m=dict(claim,repository='evil/repo')),False)
    test('claim-epoch',args(m=dict(claim,epoch=1)),False)
    test('claim-expired',args(m=dict(claim,expiresAt=n)),False)
    test('claim-future',args(m=dict(claim,issuedAt=n+1)),False)
    bad=raw(dict(purpose='download-only',approved=True,updateChannel=None,release=release,commit=commit))
    test('approved-manifest',args(m=dict(claim,manifestSha256=sha(bad)),body=bad),False)
    pending=raw(dict(channel='RC2-TESTING',approved=False,commit=commit,sequence=1,issuedAt=n-5,expiresAt=n+500))
    sig=p/'release.sig'
    sig.write_bytes(sign(pending,root))
    assert verify_release(pending,sig,rpub,allow_pending=True,expected_channel='RC2-TESTING')['approved'] is False
    print('legacy root pending accepted PASS')
    # Real unmodified RC2 verifier; substitute the operational key's signature
    # for a legacy update even with a fully valid pending body.
    sig.write_bytes(sign(pending,op))
    try: verify_release(pending,sig,rpub,allow_pending=True,expected_channel='RC2-TESTING')
    except subprocess.CalledProcessError: print('legacy rejects operational signer PASS')
    else: raise AssertionError('operational signer trusted by RC2')
    sig.write_bytes(sign(raw(cert),root))
    try: verify_release(raw(cert),sig,rpub,allow_pending=True,expected_channel='RC2-TESTING')
    except (ValueError,KeyError): print('legacy rejects delegation schema PASS')
    else: raise AssertionError('delegation interpreted as update')
if __name__=='__main__': run()
