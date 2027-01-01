"""Read exact downloaded candidate bytes; no extraction/publishing/signing."""
import hashlib,json,os,re,sys
from pathlib import Path
SOURCE='66d74ed46fc9a967df3224240269f98eef7e673b'
TREE='ec861e110633bdf9319ceb9c25671a51bd6a061e'
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def verify(root,source,edition,pins):
    root,source=Path(root),Path(source)
    if edition not in ('kde','xfce'):raise ValueError('edition')
    name=f'AyusOS-NixOS-1.0-STABLE-{edition}.iso';m=root/'metadata'
    if not re.fullmatch(r'[a-f0-9]{40}',pins['source_sha']):raise ValueError('remote source commit')
    expected={'COMMIT':pins['source_sha'],'TREE':TREE,'BUILD_WORKFLOW_COMMIT':pins['build_sha'],'BUILD_RUN':str(pins['run_id']),'BUILD_ATTEMPT':'1','STATUS':'UNSIGNED_CANDIDATE_NOT_APPROVED_NOT_RELEASE','ISO_FILENAME':name,'SIZE':str(pins['iso_bytes']),'SOURCE_NAR':pins['source_nar']}
    copies={'flake.lock':'flake.lock',**{k:'config/'+k for k in ('managed-packages.json','release-identity.json','stable-channel.json','stable-source-paths.json','stable-public.pem')}}
    allfiles={name,'metadata/SHA256SUMS'}|{'metadata/'+n for n in set(expected)|set(copies)}
    found=set()
    for p in root.rglob('*'):
        if p.is_symlink():raise ValueError('symbolic link in downloaded artifact')
        if p.is_file():found.add(p.relative_to(root).as_posix())
        elif not p.is_dir():raise ValueError('unexpected artifact node')
    if found!=allfiles:raise ValueError('artifact file inventory')
    for k,v in expected.items():
        if (m/k).read_bytes()!=(v+'\n').encode():raise ValueError('metadata '+k)
    for k,v in copies.items():
        if (m/k).read_bytes()!=(source/v).read_bytes():raise ValueError('source metadata '+k)
    if (m/'SHA256SUMS').read_bytes()!=(pins['iso_sha']+'  '+name+'\n').encode():raise ValueError('sha metadata')
    iso=root/name
    if iso.stat().st_size!=pins['iso_bytes'] or sha(iso)!=pins['iso_sha']:raise ValueError('ISO bytes')
    print('EXACT_CACHED_CANDIDATE_ISO_PASS_NOT_RELEASE',edition,pins['iso_sha'])
    return iso
if __name__=='__main__':verify(*sys.argv[1:4],json.loads(Path(sys.argv[4]).read_bytes()))
