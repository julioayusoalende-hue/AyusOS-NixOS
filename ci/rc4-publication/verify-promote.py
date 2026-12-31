import os,json,subprocess,re,hashlib
from pathlib import Path
from stage import COMMIT,TREE,PEM_SHA,require,sha
ROOT=Path(__file__).parent
repo=os.environ['GITHUB_REPOSITORY']
ID=int(os.environ['RELEASE_ID'])
pins=json.loads((ROOT/'ASSET-PINS.json').read_text())
m=json.loads((ROOT/'RC4-DOWNLOAD-MANIFEST-UNSIGNED.json').read_bytes())
mh='b3a4342217914e8ddf7f3b8bbd745ceabb9d12d4cf659d05a8e67eed66fbc70b'
sh='6121a283589d9923c5c41f46e2da6fc8949c8714bd9398d5faaec4afe7b8e459'
require(sha(ROOT/'RC4-DOWNLOAD-MANIFEST-UNSIGNED.json')==mh,'manifest pin')
expected={r['name']:(r['bytes'],r['sha256']) for r in m['source']}
for a in m['images'].values():
 for r in a['parts']+[a['checksum']]: expected[r['name']]=(r['bytes'],r['sha256'])
expected['MANIFEST.json']=(4972,mh);expected['MANIFEST.json.sig']=(384,sh)
for name,digest in [('MANIFEST.json',mh),('MANIFEST.json.sig',sh)]:
 body=(digest+'  '+name+'\n').encode()
 expected[name+'.sha256']=(len(body),hashlib.sha256(body).hexdigest())
require(len(expected)==len(pins)==23 and set(expected)==set(pins),'asset pin set')
def api(path):
 return json.loads(subprocess.check_output(['gh','api',path]))
def release(draft):
 r=api(f'repos/{repo}/releases/{ID}')
 require(r['id']==ID and r['draft'] is draft and r['prerelease'] is True and r['tag_name']=='RC4-TESTING' and r['target_commitish']==COMMIT,'release state')
 require('19 de 20' in r['body'] and 'No se ha aprobado' in r['body'],'warning text missing')
 a={x['name']:x for x in r['assets']}
 require(len(a)==len(r['assets'])==23 and set(a)==set(expected),'asset set')
 for name,asset in a.items():
  size,digest=expected[name]; require(asset['id']==pins[name] and asset['size']==size and asset['digest']=='sha256:'+digest and asset['state']=='uploaded','asset metadata '+name)
 return r
def ref(name):return api(f'repos/{repo}/git/ref/{name}')['object']['sha']
def tag():
 obj=api(f'repos/{repo}/git/ref/tags/RC4-TESTING')['object']
 if obj['type']=='tag':obj=api(f'repos/{repo}/git/tags/{obj["sha"]}')['object']
 require(obj['type']=='commit' and obj['sha']==COMMIT,'tag target')
 require(api(f'repos/{repo}/git/commits/{COMMIT}')['tree']['sha']==TREE,'tree')
def verify_small(path):
 root=Path(path)
 for name in ('MANIFEST.json','MANIFEST.json.sig','MANIFEST.json.sha256','MANIFEST.json.sig.sha256','AyusOS-NixOS-PUBLIC-KEY.pem','PUBLIC-KEY-FINGERPRINTS.txt'):
  size,digest=expected[name];p=root/name;require(p.stat().st_size==size and sha(p)==digest,'downloaded metadata '+name)
 require(sha(root/'AyusOS-NixOS-PUBLIC-KEY.pem')==PEM_SHA,'root')
 subprocess.run(['openssl','dgst','-sha256','-verify',str(root/'AyusOS-NixOS-PUBLIC-KEY.pem'),'-signature',str(root/'MANIFEST.json.sig'),str(root/'MANIFEST.json')],check=True)
if __name__=='__main__':
 import sys
 phase=sys.argv[1]
 if phase=='pre':release(True);verify_small(sys.argv[2]);print('RC4_DRAFT_PINNED_SIGNATURE_AND_ASSETS_PASS')
 elif phase=='post':release(False);tag();verify_small(sys.argv[2]);print('RC4_PUBLIC_PINNED_SIGNATURE_TAG_AND_ASSETS_PASS')
 else:raise SystemExit('unknown phase')
