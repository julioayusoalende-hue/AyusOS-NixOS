#!/usr/bin/env python3
"""Verify signed, exact assets before creating or publishing a GitHub release."""
import hashlib,json,shutil,stat,subprocess,sys,zipfile
from pathlib import Path
COMMIT='6f2a192fd2db6d0c068ed436a4efcc6824efbfb9'
TREE='6aca8b20d874c6876ec1c67d287a18461235046c'
MANIFEST='a13ae52f0ad6349eb1a51dfca5665d0aadc8794c7ade4a7b73c60baf09b4f8a1'
SIGNATURE='9a0d547407f99fdc4c9a4938895fea10e6ed6d6b17124592ea3c31704bfb3ea8'
PEM='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
PINS={'kde':(18452394146,5353464682,'078989fac6bde0a98b20f4f67f92f58bea82b59498ea264bb26361414ea3de2c'), 'xfce':(18453270916,4538420111,'14044844cb61c5ed73d0987e68aa0ec6ef1bb48b7d651003fbad6ad9960c38e9')}
def req(v,m):
 if not v:raise RuntimeError(m)
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def rec(p):return {'name':p.name,'bytes':p.stat().st_size,'sha256':sha(p)}
def git(src,*args):return subprocess.check_output(['git','-C',str(src),*args],text=True).strip()
def manifest(public,key):
 m=public/'MANIFEST.json';s=public/'MANIFEST.json.sig';req(sha(m)==MANIFEST and sha(s)==SIGNATURE and s.stat().st_size==384 and sha(key)==PEM,'signed manifest mismatch')
 subprocess.run(['openssl','dgst','-sha256','-verify',str(key),'-signature',str(s),str(m)],check=True)
 for f in (m,s):req((public/(f.name+'.sha256')).read_bytes()==(sha(f)+'  '+f.name+'\n').encode(),'checksum mismatch')
 obj=json.loads(m.read_text());req(obj['commit']==COMMIT and obj['tree']==TREE and obj['releaseQualified'] is True and obj['approved'] is False and obj['purpose']=='download-only' and obj['channel']=='STABLE' and obj['experimental'] is False,'manifest release identity')
 req(set(obj['images'])==set(PINS),'edition mismatch');return obj
def source(src,public,out):
 req(git(src,'rev-parse','HEAD')==COMMIT and git(src,'rev-parse','HEAD^{tree}')==TREE and not git(src,'status','--porcelain'),'source mismatch')
 key=src/'config/stable-public.pem';m=manifest(public,key);out.mkdir()
 for p in public.iterdir():req(p.is_file() and not p.is_symlink(),'unexpected pub file');shutil.copyfile(p,out/p.name)
 for name in ('flake.lock','LICENSE','THIRD_PARTY_NOTICES.md'):shutil.copyfile(src/name,out/name)
 for name in ('managed-packages.json','release-identity.json','stable-channel.json','stable-source-paths.json'):shutil.copyfile(src/'config'/name,out/name)
 shutil.copyfile(key,out/'AyusOS-NixOS-PUBLIC-KEY.pem')
 (out/'COMMIT').write_text(COMMIT+'\n');(out/'SOURCE-NAR').write_text(m['sourceNar']+'\n')
 archive=out/'AyusOS-NixOS-1.0-STABLE-source.tar.gz'
 with archive.open('wb') as f:
  p=subprocess.Popen(['git','-C',str(src),'archive','--format=tar','--prefix=AyusOS-NixOS-1.0-STABLE/',COMMIT],stdout=subprocess.PIPE)
  subprocess.run(['gzip','-n'],stdin=p.stdout,stdout=f,check=True);p.stdout.close();req(p.wait()==0,'git archive failed')
 req(all(rec(out/x['name'])==x for x in m['source']),'source asset mismatch')
 req({p.name for p in out.iterdir()}=={x['name'] for x in m['source']}|{'MANIFEST.json','MANIFEST.json.sig','MANIFEST.json.sha256','MANIFEST.json.sig.sha256'},'source inventory mismatch')
 print('ALL_SIGNED_SOURCE_ASSETS_PASS')
def parts(de,archive,public,key,out):
 m=manifest(public,key);e=m['images'][de];_,n,h=PINS[de]
 req(archive.stat().st_size==n and sha(archive)==h,'staging ZIP mismatch')
 records={r['name']:r for r in e['parts']+[e['checksum']]};out.mkdir()
 with zipfile.ZipFile(archive) as z:
  req(len(z.infolist())==len(records),'zip inventory')
  seen=set()
  for i in z.infolist():
   mode=i.external_attr>>16;req(not stat.S_ISLNK(mode) and stat.S_IFMT(mode) in (0,stat.S_IFREG) and i.filename in records and i.filename not in seen and i.file_size==records[i.filename]['bytes'],'unexpected ZIP entry')
   seen.add(i.filename);r=records[i.filename];dest=out/i.filename
   with z.open(i) as s,dest.open('xb') as f:shutil.copyfileobj(s,f,1024*1024)
   req(rec(dest)==r,'signed part bytes mismatch')
  req(seen==set(records),'partial archive')
 digest=hashlib.sha256();n=0
 for r in e['parts']:
  with (out/r['name']).open('rb') as f:
   while chunk:=f.read(8*1024*1024):digest.update(chunk);n+=len(chunk)
 req(n==e['bytes'] and digest.hexdigest()==e['sha256'],'reassembled ISO mismatch')
 print('ALL_SIGNED_PARTS_EXACT_PASS',de,e['sha256'])
def release(public,key,api,expected_draft):
 m=manifest(public,key);obj=json.loads(api.read_text())
 req(obj['tag_name']=='1.0-STABLE' and obj['draft'] is expected_draft and obj['prerelease'] is False,'release status')
 expected={x['name']:x for x in m['source']}
 for e in m['images'].values():
  for x in e['parts']+[e['checksum']]:req(x['name'] not in expected,'duplicate name');expected[x['name']]=x
 for n in ('MANIFEST.json','MANIFEST.json.sig','MANIFEST.json.sha256','MANIFEST.json.sig.sha256'):expected[n]=rec(public/n)
 actual={x['name']:x for x in obj['assets']};req(len(actual)==len(obj['assets'])==len(expected) and set(actual)==set(expected),'release asset inventory')
 for n,x in actual.items():req(x['state']=='uploaded' and x['size']==expected[n]['bytes'] and x['digest']=='sha256:'+expected[n]['sha256'],'asset digest '+n)
 print('ALL_RELEASE_ASSETS_EXACT',len(expected),obj['id'])
if __name__=='__main__':
 mode=sys.argv[1]
 if mode=='source':source(*map(Path,sys.argv[2:]))
 elif mode=='parts':parts(sys.argv[2],*map(Path,sys.argv[3:]))
 elif mode=='release':release(*map(Path,sys.argv[2:5]),sys.argv[5]=='true')
 else:raise SystemExit(2)
