"""Only publish synthetic lab evidence as transient CI artifacts; never release approval."""
from pathlib import Path
import hashlib,json,re,sys

root=Path(sys.argv[1]).resolve(strict=True)
report=Path(sys.argv[2]).resolve(strict=True)
files=[]
# Files only in explicitly selected evidence directory. Never qcow, state or keys.
for p in sorted(root.iterdir()):
    if not p.is_file() or p.is_symlink() or p.suffix not in ('.png','.txt','.log','.sha256'):
        continue
    data=p.read_bytes()
    if p.suffix!='.png':
        if b'/home/julio' in data or re.search(rb'-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----',data):
            raise SystemExit('Evidence excluded: private data pattern in '+p.name)
        for token in (b'Rc3LabOnly4v7',b'Rc3DiskOnly8w9',b'rc3-share-only',b'ayusos-lab-only'):
            data=data.replace(token,b'[SYNTHETIC PASSWORD REDACTED]')
        p.write_bytes(data)
    files.append(dict(name=p.name,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data)))
for token in (b'Rc3LabOnly4v7',b'Rc3DiskOnly8w9',b'rc3-share-only',b'ayusos-lab-only'):
    report.write_bytes(report.read_bytes().replace(token,b'[SYNTHETIC PASSWORD REDACTED]'))
r=json.loads(report.read_text())
assert r.get('status') in {
    'UNSIGNED LAB REPORT; NOT RELEASE APPROVAL',
    'UNSIGNED COMPONENT LAB; NO RELEASE GATES APPROVED',
    'UNSIGNED EXACT INSTALLATION LAB; REMAINING RELEASE GATES PENDING'}
if r.get('installMode')=='manual exact embedded profile; NOT Calamares':
    assert all(v.get('status')=='pending' for v in r['gates'].values())
    assert 'componentEvidence' in r
    assert r.get('status')=='UNSIGNED COMPONENT LAB; NO RELEASE GATES APPROVED'
body=report.read_bytes()
assert b'/home/julio' not in body and b'PRIVATE KEY-----' not in body
manifest=dict(edition=r['edition'],commit=r['commit'],tree=r['tree'],isoSha256=r['isoSha256'],
              reportSha256=hashlib.sha256(body).hexdigest(),status='UNSIGNED LAB ONLY',
              files=files)
(root/'EVIDENCE-MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
print('SANITIZED_SYNTHETIC_EVIDENCE',len(files),'files')
