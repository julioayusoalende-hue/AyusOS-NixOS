#!/usr/bin/env python3
"""RC4 experimental DOWNLOAD staging only. No signing, release or update channel writes."""
import argparse, hashlib, json, os, re, shutil, subprocess as sp, zipfile
from pathlib import Path
COMMIT='53ce7e0708052729b4689f26026750c5a652d9e9'
TREE='4d89607e50c7f4b23a685efd40ad3bdf6ce8e420'
NAR='sha256-8tJUbJQPNuVgeQGlWYuLVuYIqL3+xubVGSGV82xYouk='
BUILD=52937980335
PEM_SHA='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
IMAGES={
 'kde':{'artifactId':18319397141,'bytes':5353463808,'sha256':'d213c6aada34f6d93575d9a84cde1e5075f0308bb82e9772d11a0f93d51ac3a2','zipBytes':5353469084,'zipSha256':'f627a1f55a415a3eccb1692ddedbcf019a000ab9bfe0e687a0b193ba459f9290'},
 'xfce':{'artifactId':18318729510,'bytes':4538419200,'sha256':'f988371e9196e26f4b4d8b3eba342aacc6519be70ed7fec197a47102c3a23dff','zipBytes':4538424479,'zipSha256':'d276efba62e14ee19b1c54dc2efe5b9034343a670e9361fa46a6b69f3c0f6b3d'}}
PART=1800000000
COMMON={'calamares-uefi-luks2','offline-first-boot','flatpak-default-apps','avatar-new-account','avatar-selection','avatar-persistence','hplip-native','bazaar-install','bazaar-remove'}
EXTRA={'kde':{'plasma-panel','plasma-animations'},'xfce':set()}
def require(v,msg):
 if not v:raise RuntimeError(msg)
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def record(p):return {'name':p.name,'bytes':p.stat().st_size,'sha256':sha(p)}
def dump(p,data):p.write_text(json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2)+'\n',encoding='utf-8')
def git(src,*args):return sp.check_output(['git','-C',str(src),*args],text=True).strip()
def source_guard(src):
 require(git(src,'rev-parse','HEAD')==COMMIT,'source commit mismatch');require(git(src,'rev-parse','HEAD^{tree}')==TREE,'source tree mismatch');require(not git(src,'status','--porcelain'),'source not clean');require(json.loads((src/'config/testing-channel.json').read_text()) is None,'unexpected update channel')
def split(de,archive,src,out,meta):
 source_guard(src);expected=IMAGES[de];require(archive.stat().st_size==expected['zipBytes'] and sha(archive)==expected['zipSha256'],'original ZIP mismatch')
 out.mkdir();meta.mkdir();name=f'AyusOS-NixOS-RC4-TESTING-{de}.iso'; internal=f'AyusOS-NixOS-RC4-DEVELOPMENT-{de}.iso';parts=[];total=hashlib.sha256();count=0
 with zipfile.ZipFile(archive) as z:
  names=z.namelist();require(names.count(internal)==1,'ambiguous input ISO name')
  require(z.getinfo(internal).file_size==expected['bytes'],'ISO archive size mismatch')
  def md(n):
   path='metadata/'+n;require(names.count(path)==1,'missing or duplicate metadata '+n);return z.read(path)
  for n,v in [('COMMIT',COMMIT),('TREE',TREE),('SOURCE-NAR',NAR),('SIZE',str(expected['bytes']))]:require(md(n).decode().strip()==v,'source identity mismatch '+n)
  require(md('IDENTITY-STATUS').startswith(b'RC4 embedded Live marker PASS; STILL NOT RELEASE APPROVAL'),'identity proof missing');require(md('ISO-CONTENT-PROOF').startswith(b'ACTUAL_ISO_EMBEDDED_RC4_LIVE_MARKER_PASS '),'Live proof missing')
  require(md('SHA256SUMS').decode().strip()==expected['sha256']+'  '+internal,'original metadata SHA mismatch')
  require(md('flake.lock')==(src/'flake.lock').read_bytes() and md('managed-packages.json')==(src/'config/managed-packages.json').read_bytes(),'lock or managed mismatch')
  with z.open(internal) as stream:
   for idx in range(3):
    p=out/f'{name}.part-{idx:02d}';remaining=min(PART,expected['bytes']-count);h=hashlib.sha256();n=0
    with p.open('xb') as f:
     while remaining:
      buf=stream.read(min(8*1024*1024,remaining));require(buf,'truncated ISO');f.write(buf);n+=len(buf);count+=len(buf);remaining-=len(buf);h.update(buf);total.update(buf)
    require(n>0 and n<2_000_000_000,'invalid part size');parts.append({'name':p.name,'bytes':n,'sha256':h.hexdigest()})
   require(not stream.read(1),'trailing unverified byte')
 require(count==expected['bytes'] and total.hexdigest()==expected['sha256'],'original ISO SHA mismatch')
 # Reassemble in streaming mode from independently written parts.
 h=hashlib.sha256();n=0
 for rec in parts:
  p=out/rec['name'];require(record(p)==rec,'part mismatch')
  with p.open('rb') as f:
   while chunk:=f.read(8*1024*1024):h.update(chunk);n+=len(chunk)
 require((n,h.hexdigest())==(expected['bytes'],expected['sha256']),'reassembly mismatch')
 ck=out/(name+'.sha256');ck.write_text(expected['sha256']+'  '+name+'\n')
 dump(meta/'image.json',{'name':name,'bytes':count,'sha256':expected['sha256'],'parts':parts,'checksum':record(ck),'originalBuildRun':BUILD,'originalArtifactId':expected['artifactId'],'originalZipSha256':expected['zipSha256']})
 print('RC4_EXACT_ORIGINAL_AND_STREAM_REASSEMBLY_PASS',de,count,total.hexdigest(),flush=True)
def manifest(src,inputs,qa_path,pem_path,out):
 source_guard(src);out.mkdir();qa=json.loads(qa_path.read_text());require(qa['purpose']=='download-only' and qa['approved'] is False,'QA must not approve update')
 require(qa['commit']==COMMIT and qa['tree']==TREE,'QA source mismatch');require(qa['summary']=={'verified':19,'pending':1,'total':20,'kde':{'verified':10,'pending':1},'xfce':{'verified':9,'pending':0}},'QA count mismatch')
 for de in IMAGES:
  tests=qa['gates'][de];require(set(tests)==COMMON|EXTRA[de],'QA gate names mismatch');require(all(t['isoSha256']==IMAGES[de]['sha256'] and t['status']==('unverified' if de=='kde' and k=='plasma-animations' else 'verified') for k,t in tests.items()),'QA gate status or image mismatch')
 require(sha(pem_path)==PEM_SHA,'published RC2 key continuity mismatch')
 images={de:json.loads((inputs/f'rc4-{de}-metadata'/'image.json').read_text()) for de in IMAGES}
 for de,im in images.items():
  e=IMAGES[de];require(im['bytes']==e['bytes'] and im['sha256']==e['sha256'] and im['originalArtifactId']==e['artifactId'] and im['originalZipSha256']==e['zipSha256'] and len(im['parts'])==3,'image metadata mismatch');require(sum(p['bytes'] for p in im['parts'])==e['bytes'] and all(0<p['bytes']<2000000000 and re.fullmatch('[a-f0-9]{64}',p['sha256']) for p in im['parts']),'part metadata mismatch')
 files={'COMMIT':COMMIT+'\n','SOURCE-NAR':NAR+'\n','SOURCE.txt':f'Exact public RC4 DEVELOPMENT source (external RC4-TESTING label): https://github.com/julioayusoalende-hue/AyusOS-NixOS/tree/{COMMIT}\nTree: {TREE}\nDownload-only experimental prerelease. No update approval.\n'}
 for name,value in files.items():(out/name).write_text(value)
 shutil.copyfile(src/'flake.lock',out/'flake.lock');shutil.copyfile(src/'config/managed-packages.json',out/'managed-packages.json');shutil.copyfile(src/'THIRD_PARTY_NOTICES.md',out/'THIRD_PARTY_NOTICES.md');shutil.copyfile(src/'LICENSE',out/'LICENSE');shutil.copyfile(qa_path,out/'QA-SUMMARY.json');shutil.copyfile(pem_path,out/'AyusOS-NixOS-PUBLIC-KEY.pem')
 der=sp.check_output(['openssl','pkey','-pubin','-in',str(out/'AyusOS-NixOS-PUBLIC-KEY.pem'),'-outform','DER']);der_sha=hashlib.sha256(der).hexdigest();require(der_sha=='04a329d743c3a833f8e17495f1fb5563b351a679b8011810a35e026945f793d8','NixOS public key fingerprint mismatch');(out/'PUBLIC-KEY-FINGERPRINTS.txt').write_text(f'PEM SHA256 {PEM_SHA}\nDER SHA256 {der_sha}\n')
 archive=out/'AyusOS-NixOS-RC4-TESTING-source.tar.gz'
 with archive.open('wb') as f:
  p=sp.Popen(['git','-C',str(src),'archive','--format=tar','--prefix=AyusOS-NixOS-RC4-TESTING/',COMMIT],stdout=sp.PIPE);q=sp.run(['gzip','-n'],stdin=p.stdout,stdout=f,check=True);p.stdout.close();require(p.wait()==0,'git archive failed')
 source=[record(p) for p in sorted(out.iterdir())]
 manifest={'schema':'ayusos.nixos.download-manifest.v1','purpose':'download-only','approved':False,'releaseQualified':False,'channel':'RC4-TESTING','experimental':True,'commit':COMMIT,'tree':TREE,'sourceNar':NAR,'originalBuildRun':BUILD,'updateChannel':None,'publicKeySha256':PEM_SHA,'publicKeyDerSha256':der_sha,'images':images,'source':source,'validation':qa['summary'],'unverifiedGates':[{'edition':'kde','gate':'plasma-animations'}]}
 dump(out/'MANIFEST.json',manifest);(out/'MANIFEST.json.sha256').write_text(sha(out/'MANIFEST.json')+'  MANIFEST.json\n')
 print('RC4_UNSIGNED_DOWNLOAD_MANIFEST_READY',sha(out/'MANIFEST.json'),len(source),'source assets; 19/20 targeted RC4 gates; NO UPDATER APPROVAL',flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();sub=p.add_subparsers(dest='mode',required=True);a=sub.add_parser('split');a.add_argument('de',choices=IMAGES);a.add_argument('archive',type=Path);a.add_argument('src',type=Path);a.add_argument('out',type=Path);a.add_argument('meta',type=Path);b=sub.add_parser('manifest');b.add_argument('src',type=Path);b.add_argument('inputs',type=Path);b.add_argument('qa',type=Path);b.add_argument('pem',type=Path);b.add_argument('out',type=Path);a=p.parse_args();split(a.de,a.archive,a.src,a.out,a.meta) if a.mode=='split' else manifest(a.src,a.inputs,a.qa,a.pem,a.out)
