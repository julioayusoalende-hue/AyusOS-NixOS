"""Synthetic CI only: verify provenance of actual same-run artifact, no secrets."""
import json,os,base64,hashlib,time,re
from pathlib import Path
from fetch_signed_artifact import gh,extract,MAX_ZIP
from delegation import require,REPO
from verify_bundle import verify_bundle
from init_state import initialize
run_id=int(os.environ['GITHUB_RUN_ID']);artifact_id=int(os.environ['ARTIFACT_ID'])
base='/repos/'+REPO+'/actions'
run=json.loads(gh(f'{base}/runs/{run_id}',256*1024))
require(run['id']==run_id and run['head_sha']==os.environ['GITHUB_SHA'] and run['head_branch']=='ci/nixos-download-signing-synthetic-20261231' and run['event']=='push' and run['path']=='.github/workflows/ci-synthetic-signing.yml','run provenance')
jobs=json.loads(gh(f'{base}/runs/{run_id}/jobs',256*1024))
origin=[j for j in jobs['jobs'] if j['name']=='synthetic-sign']
require(len(origin)==1 and origin[0]['conclusion']=='success','signing job success')
a=json.loads(gh(f'{base}/artifacts/{artifact_id}',256*1024))
require(a['id']==artifact_id and a['name']=='nixos-signing-synthetic-public' and not a['expired'] and a['workflow_run']['id']==run_id and a['workflow_run']['head_sha']==os.environ['GITHUB_SHA'],'artifact provenance')
require(0<a['size_in_bytes']<=MAX_ZIP and re.fullmatch('sha256:[0-9a-f]{64}',a['digest']),'artifact metadata')
blob=gh(f'{base}/artifacts/{artifact_id}/zip',MAX_ZIP)
require(len(blob)==a['size_in_bytes'] and hashlib.sha256(blob).hexdigest()==a['digest'][7:],'artifact bytes')
extract(blob,'downloaded-synthetic')
Path('policy.json').write_text(json.dumps(dict(rootPin=os.environ['ROOT_PIN'],minimumSerial=7,minimumEpoch=2)))
Path('handoff.json').write_bytes(base64.b64decode(os.environ['HANDOFF_B64'],validate=True))
initialize('trust-state')
for _ in range(2): assert verify_bundle('downloaded-synthetic','policy.json','handoff.json','trust-state',int(time.time()))
print(f'ACTUAL_ARTIFACT_PROVENANCE_PASS run={run_id} job={origin[0]["id"]} artifact={artifact_id} digest={a["digest"]}')
