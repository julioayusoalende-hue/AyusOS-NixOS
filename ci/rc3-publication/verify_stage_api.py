#!/usr/bin/env python3
import json,os,subprocess as sp
repo=os.environ['GITHUB_REPOSITORY']
expected=[(18307378124,'rc3-kde-verified-parts',5342884751,'8d58a8c9187db8bb66bf3434deab9ba8d9f4bdaed3e3c5bfc7ca2a7b485e095a'),(18307384052,'rc3-xfce-verified-parts',4502293400,'a7954f0bee9aa3f1fc7ec79a7282a88a28ea70a0f3f5a4ea6caac0f81f40801e'),(18307823900,'rc3-unsigned-download-manifest-source',23535946,'c5bdd4be3608cf02950172de76e5957389e6d4f1d7b2998cf3f9b73c1c21f771')]
for id,name,size,digest in expected:
 a=json.loads(sp.check_output(['gh','api',f'repos/{repo}/actions/artifacts/{id}']))
 assert (a['id'],a['name'],a['size_in_bytes'],a['digest'],a['expired'])==(id,name,size,'sha256:'+digest,False)
 assert a['workflow_run']['id']==52911116121 and a['workflow_run']['head_sha']=='c8d0a58618ec6e2ffb1260361c9a0e8f3e3ce103'
 print('RC3_PINNED_STAGING_ARTIFACT_PASS',id,name,size,digest)
