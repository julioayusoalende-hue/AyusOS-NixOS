#!/usr/bin/env python3
"""RC3 experimental DOWNLOAD staging only. No signing, release or update channel writes."""
import argparse, hashlib, json, os, re, shutil, subprocess as sp, zipfile
from pathlib import Path
COMMIT='ffbd2a7b0ec6a59d000a76e220884c0c3fe43f43'
TREE='c09c146e26f827acadc6ebbd91766c417108c756'
NAR='sha256-KOoxffMQq2gRHjUlO4C6iGgdngLOqEAZBgiFqKi1v34='
BUILD=52844013131
PEM_SHA='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
IMAGES={
 'kde':{'artifactId':18280831442,'bytes':5342883840,'sha256':'497b7fd306db19f91e0927ddb7fff6883002f70bf4e9c5d1cb95fe86d66627d8','zipBytes':5342889104,'zipSha256':'0861b84e73664e7a5c08587163dddf9f7c5f35576c39fba80d11b0944d172f1e'},
 'xfce':{'artifactId':18280511570,'bytes':4502292480,'sha256':'9750ed70cec5b22a09eaaccb780e21e16797964534d26f0f2ea71cc5f8ed46cc','zipBytes':4502297747,'zipSha256':'893110717ca48eacf71367420671d67915e2e8448d33edb5b3cf4b579d21b06d'}}
PART=1800000000
COMMON={'uefi','luks2','rollback','two-disks','recovery-keep','recovery-erase','resume','offline','bazaar','office','chromium-theme','auto-update','notification','external-backup','printing','scanner','thunderbird-es','smb','flatpak-default-apps'}
EXTRA={'kde':{'plasma-panel','plasma-animations','dolphin-defaults'},'xfce':{'xfce-panel'}}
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
 out.mkdir();meta.mkdir();name=f'AyusOS-NixOS-RC3-TESTING-{de}.iso';parts=[];total=hashlib.sha256();count=0
 with zipfile.ZipFile(archive) as z:
  names=z.namelist();require(names.count(name)==1,'ambiguous input ISO name')
  require(z.getinfo(name).file_size==expected['bytes'],'ISO archive size mismatch')
  def md(n):
   path='metadata/'+n;require(names.count(path)==1,'missing or duplicate metadata '+n);return z.read(path)
  for n,v in [('COMMIT',COMMIT),('TREE',TREE),('SOURCE-NAR',NAR),('SIZE',str(expected['bytes']))]:require(md(n).decode().strip()==v,'source identity mismatch '+n)
  require(md('IDENTITY-STATUS').startswith(b'RC3 embedded Live marker PASS; STILL NOT RELEASE APPROVAL'),'identity proof missing');require(md('ISO-CONTENT-PROOF').startswith(b'ACTUAL_ISO_EMBEDDED_RC3_LIVE_MARKER_PASS '),'Live proof missing')
  require(md('SHA256SUMS').decode().strip()==expected['sha256']+'  '+name,'original metadata SHA mismatch')
  require(md('flake.lock')==(src/'flake.lock').read_bytes() and md('managed-packages.json')==(src/'config/managed-packages.json').read_bytes(),'lock or managed mismatch')
  with z.open(name) as stream:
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
 print('RC3_EXACT_ORIGINAL_AND_STREAM_REASSEMBLY_PASS',de,count,total.hexdigest(),flush=True)
def manifest(src,inputs,qa_path,pem_path,out):
 source_guard(src);out.mkdir();qa=json.loads(qa_path.read_text());require(qa['purpose']=='download-only' and qa['approved'] is False,'QA must not approve update')
 require(qa['commit']==COMMIT and qa['tree']==TREE,'QA source mismatch');require(qa['summary']=={'verified':40,'pending':2,'total':42,'kde':{'verified':21,'pending':1},'xfce':{'verified':19,'pending':1}},'QA count mismatch')
 for de in IMAGES:
  tests=qa['gates'][de];require(set(tests)==COMMON|EXTRA[de],'QA gate names mismatch');require(all(t['isoSha256']==IMAGES[de]['sha256'] and t['status']==('unverified' if k=='bazaar' else 'verified') for k,t in tests.items()),'QA gate status or image mismatch')
 require(sha(pem_path)==PEM_SHA,'published RC2 key continuity mismatch')
 images={de:json.loads((inputs/f'rc3-{de}-metadata'/'image.json').read_text()) for de in IMAGES}
 for de,im in images.items():
  e=IMAGES[de];require(im['bytes']==e['bytes'] and im['sha256']==e['sha256'] and im['originalArtifactId']==e['artifactId'] and im['originalZipSha256']==e['zipSha256'] and len(im['parts'])==3,'image metadata mismatch');require(sum(p['bytes'] for p in im['parts'])==e['bytes'] and all(0<p['bytes']<2000000000 and re.fullmatch('[a-f0-9]{64}',p['sha256']) for p in im['parts']),'part metadata mismatch')
 files={'COMMIT':COMMIT+'\n','SOURCE-NAR':NAR+'\n','SOURCE.txt':f'Exact public RC3 source: https://github.com/julioayusoalende-hue/AyusOS-NixOS/tree/{COMMIT}\nTree: {TREE}\nDownload-only experimental prerelease. No update approval.\n'}
 for name,value in files.items():(out/name).write_text(value)
 shutil.copyfile(src/'flake.lock',out/'flake.lock');shutil.copyfile(src/'config/managed-packages.json',out/'managed-packages.json');shutil.copyfile(src/'THIRD_PARTY_NOTICES.md',out/'THIRD_PARTY_NOTICES.md');shutil.copyfile(src/'LICENSE',out/'LICENSE');shutil.copyfile(qa_path,out/'QA-SUMMARY.json');shutil.copyfile(pem_path,out/'AyusOS-NixOS-PUBLIC-KEY.pem')
 der=sp.check_output(['openssl','pkey','-pubin','-in',str(out/'AyusOS-NixOS-PUBLIC-KEY.pem'),'-outform','DER']);der_sha=hashlib.sha256(der).hexdigest();require(der_sha=='04a329d743c3a833f8e17495f1fb5563b351a679b8011810a35e026945f793d8','NixOS public key fingerprint mismatch');(out/'PUBLIC-KEY-FINGERPRINTS.txt').write_text(f'PEM SHA256 {PEM_SHA}\nDER SHA256 {der_sha}\n')
 archive=out/'AyusOS-NixOS-RC3-TESTING-source.tar.gz'
 with archive.open('wb') as f:
  p=sp.Popen(['git','-C',str(src),'archive','--format=tar','--prefix=AyusOS-NixOS-RC3-TESTING/',COMMIT],stdout=sp.PIPE);q=sp.run(['gzip','-n'],stdin=p.stdout,stdout=f,check=True);p.stdout.close();require(p.wait()==0,'git archive failed')
 source=[record(p) for p in sorted(out.iterdir())]
 manifest={'schema':'ayusos.nixos.download-manifest.v1','purpose':'download-only','approved':False,'releaseQualified':False,'channel':'RC3-TESTING','experimental':True,'commit':COMMIT,'tree':TREE,'sourceNar':NAR,'originalBuildRun':BUILD,'updateChannel':None,'publicKeySha256':PEM_SHA,'publicKeyDerSha256':der_sha,'images':images,'source':source,'validation':qa['summary'],'unverifiedGates':[{'edition':'kde','gate':'bazaar'},{'edition':'xfce','gate':'bazaar'}]}
 dump(out/'MANIFEST.json',manifest);(out/'MANIFEST.json.sha256').write_text(sha(out/'MANIFEST.json')+'  MANIFEST.json\n')
 print('RC3_UNSIGNED_DOWNLOAD_MANIFEST_READY',sha(out/'MANIFEST.json'),len(source),'source assets; 40/42; NO UPDATER APPROVAL',flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();sub=p.add_subparsers(dest='mode',required=True);a=sub.add_parser('split');a.add_argument('de',choices=IMAGES);a.add_argument('archive',type=Path);a.add_argument('src',type=Path);a.add_argument('out',type=Path);a.add_argument('meta',type=Path);b=sub.add_parser('manifest');b.add_argument('src',type=Path);b.add_argument('inputs',type=Path);b.add_argument('qa',type=Path);b.add_argument('pem',type=Path);b.add_argument('out',type=Path);a=p.parse_args();split(a.de,a.archive,a.src,a.out,a.meta) if a.mode=='split' else manifest(a.src,a.inputs,a.qa,a.pem,a.out)
