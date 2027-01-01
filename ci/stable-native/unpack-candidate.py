"""Strict Zip64 extraction of exact GitHub candidate artifact, no writes beyond new scratch root."""
import hashlib,stat,sys,zipfile
from pathlib import Path
from candidate_custody import verify
import json

def unpack(archive,root,source,edition,pins):
    archive,root=Path(archive),Path(root)
    if root.exists() or root.is_symlink():raise ValueError('destination already exists')
    expected=f'AyusOS-NixOS-1.0-STABLE-{edition}.iso'
    allowed={expected}|{'metadata/'+n for n in ('COMMIT','TREE','BUILD_WORKFLOW_COMMIT','BUILD_RUN','BUILD_ATTEMPT','STATUS','ISO_FILENAME','SIZE','SOURCE_NAR','SHA256SUMS','flake.lock','managed-packages.json','release-identity.json','stable-channel.json','stable-source-paths.json','stable-public.pem')}
    root.mkdir(mode=0o700,parents=False)
    h=hashlib.sha256()
    with archive.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    if h.hexdigest()!=pins['artifact_zip_sha']:raise ValueError('artifact ZIP digest')
    with zipfile.ZipFile(archive) as z:
        seen=set()
        for i in z.infolist():
            n=i.filename;mode=i.external_attr>>16
            if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR)):
                raise ValueError('symlink or special archive entry')
            if i.is_dir():
                if n!='metadata/':raise ValueError('unexpected archive dir')
                continue
            if n not in allowed or n in seen:raise ValueError('unexpected or duplicate archive file')
            seen.add(n)
            if i.file_size!=(pins['iso_bytes'] if n==expected else i.file_size) or (n!=expected and not 0<i.file_size<=512*1024):
                raise ValueError('unexpected file size')
        if seen!=allowed:raise ValueError('incomplete archive')
        for n in sorted(seen):
            dest=root/n;dest.parent.mkdir(mode=0o700,exist_ok=True)
            with z.open(n) as src,dest.open('xb') as out:
                maxsize=pins['iso_bytes'] if n==expected else 512*1024
                total=0
                for chunk in iter(lambda:src.read(1024*1024),b''):
                    total+=len(chunk)
                    if total>maxsize:raise ValueError('oversize extracted candidate')
                    out.write(chunk)
    verify(root,source,edition,pins)
if __name__=='__main__':unpack(*sys.argv[1:5],json.loads(Path(sys.argv[5]).read_bytes()))
