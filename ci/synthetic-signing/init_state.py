"""Trust store provisioning. Run explicitly once in a new private directory."""
import os,sys,json
from pathlib import Path
def initialize(path):
    path=Path(path); path.mkdir(mode=0o700)
    fd=os.open(path/'state.json',os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f:
        json.dump(dict(serial=0,epoch=0,digest=None,cert=None,signer=None,revoked=[]),f)
        f.flush();os.fsync(f.fileno())
    fd=os.open(path,os.O_DIRECTORY|os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)
if __name__=='__main__': initialize(sys.argv[1])
