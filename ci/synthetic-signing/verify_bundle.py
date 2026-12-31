"""Public bundle verifier with persistent initialized private trust state."""
import sys,time
from pathlib import Path
from signer import check_handoff
from delegation import read_json
from trust_index import verify_current_download
def verify_bundle(bundle,policy,handoff,state,now):
    b=Path(bundle);p=read_json(Path(policy).read_bytes());h=read_json(Path(handoff).read_bytes())
    manifest=(b/'MANIFEST.json').read_bytes()
    check_handoff(h,manifest)
    return verify_current_download(index_raw=(b/'index.json').read_bytes(),index_sig=(b/'index.sig').read_bytes(),
       state_dir=Path(state),minimum_serial=p['minimumSerial'],minimum_epoch=p['minimumEpoch'],root_pem=(b/'root.pem').read_bytes(),
       root_pin=p['rootPin'],signer_pem=(b/'download.pem').read_bytes(),delegation=(b/'delegation.json').read_bytes(),
       delegation_sig=(b/'delegation.sig').read_bytes(),claim=(b/'claim.json').read_bytes(),claim_sig=(b/'claim.sig').read_bytes(),
       manifest=manifest,now=now,expected_release=h['release'],expected_commit=h['commit'],expected_manifest=h['manifestSha256'])
if __name__=='__main__':
    assert verify_bundle(*sys.argv[1:],now=int(time.time()))
    print('Validated download authenticity only; verify full ISO/part hashes separately.')
