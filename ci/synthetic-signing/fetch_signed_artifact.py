"""Fetch only a reviewed signer job artifact. No code execution from archive."""
import hashlib,io,json,os,stat,subprocess,sys,zipfile
from pathlib import Path
from delegation import HEX,REPO,read_json,require,schema
FILES={'claim.json':256*1024,'claim.sig':8192,'MANIFEST.json':256*1024,'root.pem':8192,'download.pem':8192,
       'delegation.json':256*1024,'delegation.sig':8192,'index.json':256*1024,'index.sig':8192}
MAX_ZIP=1024*1024
def extract(blob,dest):
    require(0<len(blob)<=MAX_ZIP,'archive size')
    dest=Path(dest)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        records=z.infolist()
        require(len(records)==len(FILES) and set(i.filename for i in records)==set(FILES),'archive allowlist')
        for i in records:
            mode=(i.external_attr>>16)&0o170000
            require(mode in (0,stat.S_IFREG) and not i.is_dir() and 0<i.file_size<=FILES[i.filename],'unsafe member')
        verified={i.filename:z.read(i) for i in records}
        require(all(len(v)==next(i.file_size for i in records if i.filename==k) for k,v in verified.items()),'truncated member')
    dest.mkdir(mode=0o700)
    for k,v in verified.items():(dest/k).write_bytes(v)
def gh(endpoint,limit):
    with subprocess.Popen(['gh','api','--method','GET',endpoint],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as p:
        try:
            body=p.stdout.read(limit+1)
            require(len(body)<=limit,'API size')
            require(p.wait(timeout=60)==0,'API request failed')
            return body
        finally:
            if p.poll() is None:p.kill();p.wait()
def fetch(pin,output):
    schema(pin,'runId artifactId workflowCommit artifactSha256 artifactBytes')
    require(all(type(pin[k]) is int and pin[k]>0 for k in ('runId','artifactId','artifactBytes')) and
        HEX(40,pin['workflowCommit']) and HEX(64,pin['artifactSha256']) and pin['artifactBytes']<=MAX_ZIP,'invalid artifact pin')
    r=pin['runId'];a=pin['artifactId'];base='/repos/'+REPO+'/actions'
    run=read_json(gh(f'{base}/runs/{r}',256*1024))
    require(run['id']==r and run['head_sha']==pin['workflowCommit'] and run['head_branch']=='download-signing-reviewed'
        and run['event']=='workflow_dispatch' and run['status']=='completed' and run['conclusion']=='success'
        and run['path']=='.github/workflows/nixos-download-signing.yml' and run['head_repository']['full_name']==REPO,
        'unexpected signer workflow provenance')
    artifact=read_json(gh(f'{base}/artifacts/{a}',256*1024))
    require(artifact['id']==a and artifact['name']=='nixos-download-signed-metadata' and artifact['expired'] is False
        and artifact['size_in_bytes']==pin['artifactBytes'] and artifact['digest']=='sha256:'+pin['artifactSha256']
        and artifact['workflow_run']['id']==r and artifact['workflow_run']['head_sha']==pin['workflowCommit'],'unexpected artifact')
    blob=gh(f'{base}/artifacts/{a}/zip',MAX_ZIP)
    require(len(blob)==pin['artifactBytes'] and hashlib.sha256(blob).hexdigest()==pin['artifactSha256'],'ZIP digest')
    extract(blob,output)
if __name__=='__main__': fetch(read_json(Path('reviewed-signer-artifact.json').read_bytes()),'signed-output')
