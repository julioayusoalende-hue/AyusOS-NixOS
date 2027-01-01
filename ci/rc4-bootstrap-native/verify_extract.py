"""Externally reviewed root loader. Verifies before extraction; NEVER executes."""
import hashlib,io,os,re,stat,subprocess,sys,tarfile,tempfile
from pathlib import Path
KEY_SHA='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
ARCHIVE_SHA='b8ff1729a3fd5260e0fddacd4a5619f6b49430dacd71f376ed54ea640371214c'
NAMES={'bootstrap.py','bootstrap-manifest.json','channel_entry.py','channel_gui.py','channel_transaction.py','hp_discovery_repair.py','original-public.pem','rc4-testing-profile.nix','rc4_policy.py','update_system.py'}
def sha(b):return hashlib.sha256(b).hexdigest()
def bounded(path,limit):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        i=os.fstat(f.fileno())
        if not stat.S_ISREG(i.st_mode) or i.st_size>limit:raise ValueError("No es fichero regular o tamaño no admitido")
        b=f.read(limit+1)
        if not 0<len(b)<=limit:raise ValueError("Tamaño no admitido")
        return b
def verify_extract(archive,sig,key,dest,*,expected_archive=ARCHIVE_SHA,expected_key=KEY_SHA,openssl='openssl'):
    raw=bounded(archive,1024*1024);signature=bounded(sig,384);pem=bounded(key,8192)
    if len(signature)!=384 or sha(raw)!=expected_archive or sha(pem)!=expected_key:raise ValueError("Hash o firma no admitido")
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp);(tmp/'key').write_bytes(pem);(tmp/'sig').write_bytes(signature)
        subprocess.run([openssl,'dgst','-sha256','-verify',tmp/'key','-signature',tmp/'sig'],input=raw,check=True)
    # Strictly inspect every member; never use extractall or trust archive paths.
    files={}
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as t:
        for i in t:
            if i.name not in NAMES or i.name in files or not i.isfile() or not 0<i.size<=131072:raise ValueError("Miembro no admitido")
            f=t.extractfile(i);data=f.read(i.size+1)
            if len(data)!=i.size:raise ValueError("Tamaño de miembro no coincide")
            files[i.name]=data
    if set(files)!=NAMES:raise ValueError("Inventario no admitido")
    dest.mkdir(mode=0o700)
    for n,b in files.items():
        fd=os.open(dest/n,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
    return dest
if __name__=='__main__':
    if os.geteuid()!=0 or len(sys.argv)!=4:raise SystemExit("Uso root: archivo firma PEM. No ejecuta contenido.")
    # Root-owned directory created atomically, child initially absent.
    root=Path(tempfile.mkdtemp(prefix='ayusos-rc4-bootstrap-',dir='/root'))
    print(verify_extract(*map(Path,sys.argv[1:]),root/'verified'))
