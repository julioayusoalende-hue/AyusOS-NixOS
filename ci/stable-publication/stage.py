#!/usr/bin/env python3
"""Stage exact prebuilt candidates only; no signing or release writes."""
import hashlib,json,stat,subprocess,sys,zipfile
from pathlib import Path
COMMIT='6f2a192fd2db6d0c068ed436a4efcc6824efbfb9'
TREE='6aca8b20d874c6876ec1c67d287a18461235046c'
NAR='sha256-V9bOTWhtIH3YZXpNCANvDzN+jTFrQuoVZezRYnX2bXM='
BUILD=53238871826
BUILD_SHA='d4216d41c47e2d702313c4d31eb4cc1e0d4f1777'
PEM='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
IMAGES={
'kde':{'artifactId':18441508831,'bytes':5353463808,'sha256':'fbd033b897c063fef2500c4efa61e68afab3537f351b39e269715827464a9f45','zipBytes':5353475047,'zipSha256':'3ae8319a1eaee502b839e0753a9f985f83c1c1b4f545eb5ea463c7923ebb12eb'},
'xfce':{'artifactId':18441957315,'bytes':4538419200,'sha256':'38de0716798d0657d3a50b5226c0969a14172d1f9aebce556bf77e465f56e6e0','zipBytes':4538430443,'zipSha256':'e288e3645a3db15c36ef33c37ea5b49b1004c8b90e23b11d0473624b945f19c1'}}
PART=1800000000
def req(v,m):
 if not v:raise RuntimeError(m)
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def rec(p):return {'name':p.name,'bytes':p.stat().st_size,'sha256':sha(p)}
def git(src,*args):return subprocess.check_output(['git','-C',str(src),*args],text=True).strip()
def split_stream(stream,out,name,length,digest,partsize=PART):
 total=hashlib.sha256();count=0;parts=[]
 while count<length:
  remaining=min(partsize,length-count);p=out/f'{name}.part-{len(parts):02d}'
  with p.open('xb') as f:
   while remaining:
    buf=stream.read(min(8*1024*1024,remaining));req(bool(buf),'truncated ISO');f.write(buf);remaining-=len(buf);count+=len(buf);total.update(buf)
  parts.append(rec(p))
 req(not stream.read(1) and count==length and total.hexdigest()==digest,'ISO digest or trailing bytes')
 h=hashlib.sha256();n=0
 for item in parts:
  p=out/item['name'];req(rec(p)==item,'part mismatch')
  with p.open('rb') as f:
   while chunk:=f.read(8*1024*1024):h.update(chunk);n+=len(chunk)
 req((n,h.hexdigest())==(length,digest),'reassembly mismatch')
 return parts
def stage(de,archive,src,out,meta):
 e=IMAGES[de];req(git(src,'rev-parse','HEAD')==COMMIT and git(src,'rev-parse','HEAD^{tree}')==TREE and not git(src,'status','--porcelain'),'source mismatch')
 req(sha(src/'config/stable-public.pem')==PEM,'public key mismatch')
 req(archive.stat().st_size==e['zipBytes'] and sha(archive)==e['zipSha256'],'ZIP mismatch')
 name=f'AyusOS-NixOS-1.0-STABLE-{de}.iso'
 expected={'COMMIT':COMMIT,'TREE':TREE,'BUILD_WORKFLOW_COMMIT':BUILD_SHA,'BUILD_RUN':str(BUILD),'BUILD_ATTEMPT':'1','STATUS':'UNSIGNED_CANDIDATE_NOT_APPROVED_NOT_RELEASE','ISO_FILENAME':name,'SIZE':str(e['bytes']),'SOURCE_NAR':NAR,'SHA256SUMS':e['sha256']+'  '+name}
 copies={'flake.lock':'flake.lock',**{k:'config/'+k for k in ('managed-packages.json','release-identity.json','stable-channel.json','stable-source-paths.json','stable-public.pem')}}
 allowed={name}|{'metadata/'+n for n in set(expected)|set(copies)}
 with zipfile.ZipFile(archive) as z:
  seen=set()
  for i in z.infolist():
   n=i.filename;mode=i.external_attr>>16
   req(not stat.S_ISLNK(mode) and stat.S_IFMT(mode) in (0,stat.S_IFREG,stat.S_IFDIR),'unexpected archive entry')
   if i.is_dir():req(n=='metadata/','unexpected dir');continue
   req(n in allowed and n not in seen,'unexpected/duplicate file');seen.add(n)
   req(i.file_size==e['bytes'] if n==name else 0<i.file_size<=512*1024,'size mismatch')
  req(seen==allowed,'inventory mismatch')
  for k,v in expected.items():req(z.read('metadata/'+k)==(v+'\n').encode(),'metadata mismatch '+k)
  for k,v in copies.items():req(z.read('metadata/'+k)==(src/v).read_bytes(),'source metadata mismatch '+k)
  out.mkdir();meta.mkdir()
  with z.open(name) as stream:parts=split_stream(stream,out,name,e['bytes'],e['sha256'])
 ck=out/(name+'.sha256');ck.write_text(e['sha256']+'  '+name+'\n')
 im={'name':name,'bytes':e['bytes'],'sha256':e['sha256'],'parts':parts,'checksum':rec(ck),'originalBuildRun':BUILD,'originalArtifactId':e['artifactId'],'originalZipSha256':e['zipSha256']}
 (meta/'image.json').write_text(json.dumps(im,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
 print('EXACT_STABLE_STAGED_WITHOUT_RELEASE_OR_SIGNING',de,e['sha256'])
if __name__=='__main__':stage(sys.argv[1],*map(Path,sys.argv[2:]))
