import os,json,tempfile,subprocess,time
from pathlib import Path
from delegation import sha,REPO
from signer import sign_claim
from verify_bundle import verify_bundle
from init_state import initialize
from test_lab import raw
def run():
  n=int(time.time())
  with tempfile.TemporaryDirectory() as d:
    p=Path(d); inp=p/'reviewed';inp.mkdir();out=p/'signed'; state=p/'state';initialize(state)
    def key(name):
      priv=p/(name+'.private'); pub=inp/(name+'.pem')
      subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072','-out',str(priv)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
      subprocess.run(['openssl','pkey','-in',str(priv),'-pubout','-out',str(pub)],check=True);return priv,pub
    r,rpub=key('root');op,opub=key('download')
    def put(name,data,key=None):
      b=raw(data);(inp/(name+'.json')).write_bytes(b)
      if key:
        (inp/(name+'.sig')).write_bytes(subprocess.run(['openssl','dgst','-sha256','-sign',str(key)],input=b,check=True,capture_output=True).stdout)
      return b
    cert=dict(schema='ayusos-delegation-v1',repository=REPO,role='download-only',epoch=2,notBefore=n-10,expiresAt=n+1000,signerSha256=sha(opub.read_bytes()))
    cb=put('delegation',cert,r)
    put('index',dict(schema='ayusos-download-index-v1',repository=REPO,role='download-only',serial=7,epoch=2,issuedAt=n-5,expiresAt=n+500,activeCertSha256=sha(cb),activeSignerSha256=sha(opub.read_bytes()),revoked=[]),r)
    m=dict(purpose='download-only',approved=False,updateChannel=None,release='RC-LAB',commit='a'*40,tree='b'*40,sourceNar='sha256-SYNTHETIC',images={x:dict(bytes=1024,sha256='c'*64) for x in ('kde','xfce')},qa=dict(passed=40,total=42,experimental=True))
    mb=put('MANIFEST',m)
    h=dict(schema='ayusos-download-handoff-v1',repository=REPO,release=m['release'],commit=m['commit'],tree=m['tree'],sourceNar=m['sourceNar'],manifestSha256=sha(mb),buildRun=99,artifacts={x:dict(id=i,**m['images'][x]) for i,x in enumerate(('kde','xfce'),1)},qaPassed=40,qaTotal=42,experimental=True)
    put('handoff',h)
    pin=sha(rpub.read_bytes());policy=p/'policy.json';policy.write_bytes(raw(dict(rootPin=pin,minimumSerial=7,minimumEpoch=2)))
    sign_claim(inp,out,op.read_bytes(),pin,7,2,n)
    assert verify_bundle(out,policy,inp/'handoff.json',state,n)
    print('signer+public verifier actual OpenSSL PASS')
    def neg(name,fn):
      try: fn()
      except (ValueError,TypeError,KeyError,OSError,subprocess.CalledProcessError): print(name,'PASS')
      else: raise AssertionError(name)
    neg('root private key rejected by operational signer',lambda:sign_claim(inp,p/'wrong',r.read_bytes(),pin,7,2,n))
    neg('signer prevents output overwrite',lambda:sign_claim(inp,out,op.read_bytes(),pin,7,2,n))
    put('MANIFEST',dict(m,tree='d'*40))
    neg('tampered source tree rejected',lambda:sign_claim(inp,p/'tree',op.read_bytes(),pin,7,2,n))
    (inp/'MANIFEST.json').write_bytes(mb)
    put('handoff',dict(h,experimental=False))
    neg('40/42 cannot become stable',lambda:sign_claim(inp,p/'stable',op.read_bytes(),pin,7,2,n))
    put('handoff',h)
    (out/'MANIFEST.json').write_bytes(raw(dict(m,commit='d'*40)))
    neg('public verifier rejects changed manifest',lambda:verify_bundle(out,policy,inp/'handoff.json',state,n))
if __name__=='__main__':run()
