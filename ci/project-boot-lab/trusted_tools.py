"""Read immutable original updater wrapper, no eval, no mutable PATH.

This helper is intended to be supplied as reviewed inline code, never loaded
from the unverified downloaded launcher. Native wrapper proof still required.
"""
import os
import hashlib
import tempfile
import re
import stat
import subprocess
from pathlib import Path
STORE=r'/nix/store/[0-9a-df-np-sv-z]{32}-[A-Za-z0-9._+?=-]+'
PYTHON=re.compile(r'^exec ('+STORE+r'/bin/python3) -I -B -c .+$',re.M)
MOD=re.compile(r'('+STORE+r'/bin)')
PIN='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'

def parse_wrapper(raw):
    if len(raw)>16384:raise ValueError('wrapper size')
    text=raw.decode('ascii')
    py=PYTHON.findall(text)
    lines=[x for x in text.splitlines() if x.startswith('export PATH=')]
    if len(py)!=1 or len(lines)!=1 or 'runpy.run_module("stable_update",run_name="__main__")' not in text:raise ValueError('unexpected immutable wrapper')
    line=lines[0].removeprefix('export PATH=')
    # Only an exact literal Nix store prefix is retained. The wrapper's
    # inherited PATH suffix is deliberately NOT used or evaluated.
    if line.startswith('"') and line.endswith('"'):line=line[1:-1]
    elif line.startswith("'") and line.endswith("'"):line=line[1:-1]
    for suffix in (':$PATH',':${PATH}',':${PATH:+:$PATH}', '${PATH:+:$PATH}'):
        if line.endswith(suffix):line=line[:-len(suffix)];break
    paths=line.split(':')
    if not paths or len(paths)>24 or any(not MOD.fullmatch(p) for p in paths) or len(set(paths))!=len(paths):raise ValueError('nonliteral runtime PATH')
    if str(Path(py[0]).parent) not in paths:raise ValueError('Python not in runtime inputs')
    return py[0],paths

def immutable_file(p,root):
    p=Path(p).resolve(strict=True);st=p.stat()
    if not str(p).startswith('/nix/store/') or not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o222 or not any(p==x or x in p.parents for x in root):raise ValueError('tool outside immutable closure')
    return p

def runtime(closure):
    closure=Path(closure).resolve(strict=True)
    if not re.fullmatch(STORE,str(closure)):raise ValueError('not a Nix boot closure')
    store=closure/'sw/bin/nix-store';p=store.resolve(strict=True)
    if not re.fullmatch(STORE+r'/bin/(?:nix-store|nix)',str(p)) or p.stat().st_uid!=0 or p.stat().st_mode&0o222:raise ValueError('untrusted nix-store')
    roots={Path(x) for x in subprocess.check_output([str(store),'-qR',str(closure)],text=True).splitlines()}
    if not roots or closure not in roots or any(not re.fullmatch(STORE,str(x)) for x in roots):raise ValueError('closure references invalid')
    wrapper=immutable_file(closure/'sw/bin/ayusos-stable-update',roots)
    py,paths=parse_wrapper(wrapper.read_bytes());python=immutable_file(py,roots)
    resolved={}
    for name in ('openssl','nix','nixos-rebuild','nix-env','systemd-ac-power'):
        choices=[Path(p)/name for p in paths if (Path(p)/name).is_file()]
        if not choices:raise ValueError('missing runtime input '+name)
        resolved[name]=immutable_file(choices[0],roots)
    return python,':'.join(paths),resolved


def copy_bounded(src,dst,limit):
    fd=os.open(src,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as r:
        st=os.fstat(r.fileno())
        if not stat.S_ISREG(st.st_mode) or not 0<st.st_size<=limit:raise ValueError('invalid input size/type')
        out=os.open(dst,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(out,'wb') as w:
            count=0
            while True:
                chunk=r.read(1024*1024)
                if not chunk:break
                count+=len(chunk)
                if count>limit:raise ValueError('input too large')
                w.write(chunk)
            if count!=st.st_size:raise ValueError('input changed')
            w.flush();os.fsync(w.fileno())

def authenticate_copy(launcher,signature,pem,openssl,work,*,expected_pin=PIN):
    # work is created by trusted caller, mode0700, owned by effective user.
    work=Path(work);st=work.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.geteuid() or stat.S_IMODE(st.st_mode)!=0o700:raise ValueError('private work directory required')
    if hashlib.sha256(pem).hexdigest()!=expected_pin:raise ValueError('pinned PEM mismatch')
    code=work/'launcher.py';sig=work/'launcher.sig';key=work/'publisher.pem'
    copy_bounded(launcher,code,192*1024*1024);copy_bounded(signature,sig,384)
    if sig.stat().st_size!=384:raise ValueError('exact RSA3072 signature required')
    fd=os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:f.write(pem)
    subprocess.run([str(openssl),'dgst','-sha256','-verify',str(key),'-signature',str(sig),str(code)],check=True,env={'PATH':'/no-path','LANG':'C'})
    return code

def run_authenticated(launcher,signature,action):
    if os.geteuid()!=0 or action not in ('--prepare','--resume','--rollback') or Path('/etc/ayusos/live').exists():raise ValueError('installed system and explicit action required')
    boot=Path('/run/booted-system').resolve(strict=True)
    if Path('/run/current-system').resolve(strict=True)!=boot or (action=='--prepare' and Path('/nix/var/nix/profiles/system').resolve(strict=True)!=boot):raise ValueError('boot/profile mismatch')
    python,paths,tools=runtime(boot)
    pem=(boot/'etc/ayusos/stable-update-public.pem').read_bytes()
    if pem!=Path('/etc/ayusos/stable-update-public.pem').read_bytes():raise ValueError('effective PEM differs from booted closure')
    with tempfile.TemporaryDirectory(prefix='ayusos-authenticated-bootstrap-',dir='/run') as work:
        code=authenticate_copy(launcher,signature,pem,tools['openssl'],work)
        env={'PATH':paths+':'+str(boot/'sw/bin'),'HOME':'/root','LANG':'C.UTF-8','TERM':os.environ.get('TERM','dumb')}
        subprocess.run([str(python),'-I','-B',str(code),action],env=env,cwd=work,check=True)
