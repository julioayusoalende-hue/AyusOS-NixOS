#!/usr/bin/env python3
"""Verify RC4 download-only signed manifest and exact split/source bytes. Not updater approval."""
import argparse,hashlib,json,re,subprocess as sp
from pathlib import Path
from stage import COMMIT,TREE,NAR,BUILD,PEM_SHA,IMAGES,COMMON,EXTRA,record,require,sha

def verify(root,expected_manifest,expected_sig):
 manifest_path=root/'MANIFEST.json';sig=root/'MANIFEST.json.sig';pem=root/'AyusOS-NixOS-PUBLIC-KEY.pem'
 require(sha(manifest_path)==expected_manifest,'Manifest changed after protected signing')
 require(sig.stat().st_size==384 and sha(sig)==expected_sig,'Signature mismatch')
 require(sha(pem)==PEM_SHA,'Unexpected key')
 der=sp.check_output(['openssl','pkey','-pubin','-in',str(pem),'-outform','DER']);require(hashlib.sha256(der).hexdigest()=='04a329d743c3a833f8e17495f1fb5563b351a679b8011810a35e026945f793d8','Key continuity mismatch')
 sp.run(['openssl','dgst','-sha256','-verify',str(pem),'-signature',str(sig),str(manifest_path)],check=True)
 m=json.loads(manifest_path.read_text())
 require(set(m)=={'schema','purpose','approved','releaseQualified','channel','experimental','commit','tree','sourceNar','originalBuildRun','updateChannel','publicKeySha256','publicKeyDerSha256','images','source','validation','unverifiedGates'},'unexpected manifest format')
 require(m['schema']=='ayusos.nixos.download-manifest.v1' and m['purpose']=='download-only' and m['approved'] is False and m['releaseQualified'] is False and m['experimental'] is True and m['channel']=='RC4-TESTING' and m['updateChannel'] is None,'NOT a download-only manifest')
 require((m['commit'],m['tree'],m['sourceNar'],m['originalBuildRun'])==(COMMIT,TREE,NAR,BUILD),'exact provenance mismatch')
 require(m['publicKeySha256']==PEM_SHA and m['publicKeyDerSha256']==hashlib.sha256(der).hexdigest(),'key metadata mismatch')
 require(m['validation']=={'verified':19,'pending':1,'total':20,'kde':{'verified':10,'pending':1},'xfce':{'verified':9,'pending':0}},'QA count mismatch')
 require(m['unverifiedGates']==[{'edition':'kde','gate':'plasma-animations'}],'unverified gates mismatch')
 names={'MANIFEST.json','MANIFEST.json.sig','MANIFEST.json.sha256','MANIFEST.json.sig.sha256'}
 def file_exact(rec):
  require(set(rec)=={'name','bytes','sha256'},'unexpected file fields');name=rec['name'];require(re.fullmatch(r'[A-Za-z0-9._-]+',name) and name not in names,'unsafe/repeated name');names.add(name);path=root/name;require(path.is_file() and not path.is_symlink() and record(path)==rec,'asset bytes mismatch '+name);return path
 for de,e in IMAGES.items():
  im=m['images'][de];require(im['name']==f'AyusOS-NixOS-RC4-TESTING-{de}.iso' and im['bytes']==e['bytes'] and im['sha256']==e['sha256'] and im['originalBuildRun']==BUILD and im['originalArtifactId']==e['artifactId'] and im['originalZipSha256']==e['zipSha256'],'image identity mismatch')
  require(len(im['parts'])==3,'expected 3 parts');h=hashlib.sha256();n=0
  for idx,rec in enumerate(im['parts']):
   require(rec['name']==im['name']+f'.part-{idx:02d}' and 0<rec['bytes']<2000000000,'invalid part')
   p=file_exact(rec)
   with p.open('rb') as f:
    while chunk:=f.read(8*1024*1024):h.update(chunk);n+=len(chunk)
  require(n==e['bytes'] and h.hexdigest()==e['sha256'],'full ISO reassembly mismatch')
  ck=file_exact(im['checksum']);require(ck.name==im['name']+'.sha256' and ck.read_text()==e['sha256']+'  '+im['name']+'\n','ISO checksum mismatch')
 require(set(m['images'])==set(IMAGES),'unexpected edition')
 expected_source={'COMMIT','SOURCE-NAR','SOURCE.txt','flake.lock','managed-packages.json','THIRD_PARTY_NOTICES.md','LICENSE','QA-SUMMARY.json','AyusOS-NixOS-PUBLIC-KEY.pem','PUBLIC-KEY-FINGERPRINTS.txt','AyusOS-NixOS-RC4-TESTING-source.tar.gz'}
 require({x['name'] for x in m['source']}==expected_source,'source asset list mismatch')
 for rec in m['source']:file_exact(rec)
 require((root/'COMMIT').read_text().strip()==COMMIT and (root/'SOURCE-NAR').read_text().strip()==NAR,'source metadata mismatch')
 qa=json.loads((root/'QA-SUMMARY.json').read_text());require(qa['approved'] is False and qa['purpose']=='download-only' and qa['commit']==COMMIT and qa['tree']==TREE and qa['summary']==m['validation'],'QA mismatch')
 for de,e in IMAGES.items():
  gates=qa['gates'][de];require(set(gates)==COMMON|EXTRA[de],'QA gate list mismatch')
  require(all(t['isoSha256']==e['sha256'] and t['status']==('unverified' if de=='kde' and k=='plasma-animations' else 'verified') for k,t in gates.items()),'QA gate mismatch')
 require((root/'MANIFEST.json.sha256').read_text()==expected_manifest+'  MANIFEST.json\n','manifest SHA file mismatch');require((root/'MANIFEST.json.sig.sha256').read_text()==expected_sig+'  MANIFEST.json.sig\n','signature SHA file mismatch')
 require(set(p.name for p in root.iterdir())==names,'unexpected release file')
 print('RC4_SIGNED_DOWNLOAD_MANIFEST_AND_ALL_EXACT_ASSETS_PASS',len(names),'19/20 targeted RC4 gates; NO UPDATER APPROVAL')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('manifest_sha');p.add_argument('signature_sha');a=p.parse_args();verify(a.root,a.manifest_sha,a.signature_sha)
