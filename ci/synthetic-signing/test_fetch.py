import io,zipfile,tempfile,stat
from pathlib import Path
from fetch_signed_artifact import extract,FILES
def bundle(extra=None,missing=None,symlink=None):
    f=io.BytesIO()
    with zipfile.ZipFile(f,'w') as z:
      for name in FILES:
        if name==missing:continue
        if name==symlink:
          item=zipfile.ZipInfo(name);item.create_system=3;item.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(item,'/etc/passwd')
        else:z.writestr(name,b'test')
      if extra:z.writestr(extra,b'untrusted')
    return f.getvalue()
with tempfile.TemporaryDirectory() as d:
  p=Path(d);extract(bundle(),p/'ok');assert set(i.name for i in (p/'ok').iterdir())==set(FILES)
  print('exact archive allowlist PASS')
  for i,b in enumerate([bundle(extra='../x'),bundle(extra='script.py'),bundle(missing='claim.sig'),bundle(symlink='root.pem'),bundle(extra='root.pem')]):
    try: extract(b,p/str(i))
    except ValueError: assert not (p/str(i)).exists();print('reject unsafe archive',i,'PASS')
    else: raise AssertionError('unsafe archive')
