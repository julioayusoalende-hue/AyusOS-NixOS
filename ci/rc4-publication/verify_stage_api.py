#!/usr/bin/env python3
import json,os,subprocess as sp
repo=os.environ['GITHUB_REPOSITORY']
expected=[(18356532513, 'rc4-kde-verified-parts', 5353464691, '89719648c38fb312928a6fba90dc5a2c4cc0e020851bfff8d4969966e6b42b2b'), (18357370525, 'rc4-xfce-verified-parts', 4538420120, '8c87134e5ba21215c10a54c22c9ef6a9e8e26d002156f83634f7294b88e3ee63'), (18357415993, 'rc4-unsigned-download-manifest-source', 24745236, '62189398ae3ec05ab48d30923d490025a7852f4e83dad3d09a8b074a5d7624dc')]
for id,name,size,digest in expected:
 a=json.loads(sp.check_output(['gh','api',f'repos/{repo}/actions/artifacts/{id}']))
 assert (a['id'],a['name'],a['size_in_bytes'],a['digest'],a['expired'])==(id,name,size,'sha256:'+digest,False)
 assert a['workflow_run']['id']==53030138491 and a['workflow_run']['head_sha']=='9b59262ca73e4328f2dcd574fd427acded291fc9'
 print('RC4_PINNED_STAGING_ARTIFACT_PASS',id,name,size,digest)
