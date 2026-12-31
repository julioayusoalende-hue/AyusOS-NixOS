"""Generate disposable synthetic signed bundle; private keys never uploaded."""
import subprocess,tempfile,time
from pathlib import Path
from delegation import sha,REPO
from signer import sign_claim
from test_lab import raw
n=int(time.time())
with tempfile.TemporaryDirectory() as d:
 p=Path(d); inp=p/'reviewed';inp.mkdir()
 def key(name):
  priv=p/(name+'.private'); pub=inp/(name+'.pem')
  subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072','-out',str(priv)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  subprocess.run(['openssl','pkey','-in',str(priv),'-pubout','-out',str(pub)],check=True);return priv,pub
 r,rpub=key('root');op,opub=key('download')
 def put(name,data,key=None):
  b=raw(data);(inp/(name+'.json')).write_bytes(b)
  if key:(inp/(name+'.sig')).write_bytes(subprocess.run(['openssl','dgst','-sha256','-sign',str(key)],input=b,check=True,capture_output=True).stdout)
  return b
 cert=dict(schema='ayusos-delegation-v1',repository=REPO,role='download-only',epoch=2,notBefore=n-10,expiresAt=n+3600,signerSha256=sha(opub.read_bytes()))
 cb=put('delegation',cert,r)
 put('index',dict(schema='ayusos-download-index-v1',repository=REPO,role='download-only',serial=7,epoch=2,issuedAt=n-5,expiresAt=n+3500,activeCertSha256=sha(cb),activeSignerSha256=sha(opub.read_bytes()),revoked=[]),r)
 m=dict(purpose='download-only',approved=False,updateChannel=None,release='RC-LAB-SYNTHETIC',commit='a'*40,tree='b'*40,sourceNar='sha256-SYNTHETIC',images={x:dict(bytes=1024,sha256='c'*64) for x in ('kde','xfce')},qa=dict(passed=40,total=42,experimental=True))
 mb=put('MANIFEST',m)
 h=dict(schema='ayusos-download-handoff-v1',repository=REPO,release=m['release'],commit=m['commit'],tree=m['tree'],sourceNar=m['sourceNar'],manifestSha256=sha(mb),buildRun=99,artifacts={x:dict(id=i,**m['images'][x]) for i,x in enumerate(('kde','xfce'),1)},qaPassed=40,qaTotal=42,experimental=True)
 put('handoff',h)
 pin=sha(rpub.read_bytes());sign_claim(inp,Path('synthetic-bundle'),op.read_bytes(),pin,7,2,n)
 # Independent verifier trust inputs from first job outputs (synthetic only).
 import os,base64
 with open(os.environ['GITHUB_OUTPUT'],'a') as f:
  f.write('root_pin='+pin+'\n')
  f.write('handoff_b64='+base64.b64encode(raw(h)).decode()+'\n')
print('Synthetic public bundle created; temp private keys destroyed.')
