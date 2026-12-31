import json,sys
from pathlib import Path
from stage import COMMIT,record,require
meta=json.load(open(sys.argv[1]));root=Path(sys.argv[2])
require(meta['tag_name']=='RC4-TESTING' and meta['target_commitish']==COMMIT and meta['draft'] is True and meta['prerelease'] is True,'unexpected release state')
assets=meta['assets'];expected={p.name:record(p) for p in root.iterdir()};require(len(assets)==len(expected) and set(a['name'] for a in assets)==set(expected),'draft asset set mismatch')
for a in assets:
 e=expected[a['name']];require(a['state']=='uploaded' and a['size']==e['bytes'] and a['digest']=='sha256:'+e['sha256'],'server mismatch '+a['name']);print(a['id'],a['name'],a['size'],a['digest'])
print('RC4_DRAFT_METADATA_ALL_EXACT_PASS',meta['id'],len(assets))
