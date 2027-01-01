"""Private disposable fixture bootstrap and HTTPS feed. Never install on a real machine."""
import base64
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tarfile
import time

SRC=Path('/etc/nixos')
STATE=Path('/var/lib/ayusos/rc4-native-fixture')
TOOLS=Path('/mnt/guest')
ARCHIVE=TOOLS/'RC4-TESTING-channel-private-V3-UNSIGNED.tar.gz'
ARCHIVE_SHA='43724e4275bf0c4440f38100e532511f343a3fd04d58a7d6ceff85ba0615f314'
OLD='d3ebd25d3288a03da5664d2b2456e9d2fead889a1f4013c6bceeea33ebc51340'
NEW='f7d88151686dfaa78543a56fdf275d906746f7d4a4d70600fed124447059f433'
PIN='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
URL='https://127.0.0.1:18443/rc4-testing'
FILES=('rc4_policy.py','channel_transaction.py','channel_entry.py','channel_gui.py','rc4-testing-profile.nix','hp_discovery_repair.py','update_system.py','original-public.pem')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def run(*a,**kw):return subprocess.run(list(a),check=True,**kw)
def guard():
    assert os.geteuid()==0
    assert subprocess.check_output(['systemd-detect-virt'],text=True).strip() in ('kvm','qemu')
    def serial(d):
        for p in (Path('/sys/class/block')/d/'serial',Path('/sys/class/block')/d/'device/serial'):
            if p.exists():return p.read_text().strip()
        raise RuntimeError('Missing lab disk identity')
    assert (serial('vda'),serial('vdb'))==('ayusos-rc3-xfce-main','ayusos-rc3-xfce-bak')
    assert 'ro' in subprocess.check_output(['findmnt','-no','OPTIONS',str(TOOLS)],text=True).strip().split(',')
    assert Path('/etc/os-release').read_text().find('AYUSOS_RELEASE=RC4-DEVELOPMENT')!=-1 or 'AYUSOS_RELEASE="RC4-DEVELOPMENT"' in Path('/etc/os-release').read_text()
def keygen():
    os.umask(0o077)
    STATE.mkdir(mode=0o700,parents=True,exist_ok=False)
    run('openssl','genpkey','-algorithm','RSA','-out',str(STATE/'signer.key'),'-pkeyopt','rsa_keygen_bits:3072',stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    run('openssl','pkey','-in',str(STATE/'signer.key'),'-pubout','-out',str(STATE/'signer.pem'))
    run('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','2','-subj','/CN=RC4 disposable lab CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign','-keyout',str(STATE/'ca.key'),'-out',str(STATE/'ca.pem'),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    run('openssl','req','-newkey','rsa:2048','-nodes','-subj','/CN=127.0.0.1','-keyout',str(STATE/'https.key'),'-out',str(STATE/'https.csr'),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    (STATE/'https.ext').write_text('subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n')
    run('openssl','x509','-req','-in',str(STATE/'https.csr'),'-CA',str(STATE/'ca.pem'),'-CAkey',str(STATE/'ca.key'),'-CAcreateserial','-days','2','-sha256','-extfile',str(STATE/'https.ext'),'-out',str(STATE/'https.pem'),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def extract_channel(dst):
    assert sha(ARCHIVE)==ARCHIVE_SHA
    dst.mkdir(mode=0o700,exist_ok=False)
    with tarfile.open(ARCHIVE,'r:gz') as t:
        for name in FILES:
            member=t.getmember(name)
            assert member.isfile() and 0<member.size<1024*1024
            (dst/name).write_bytes(t.extractfile(member).read())
            (dst/name).chmod(0o644)
    assert sha(dst/'original-public.pem')==PIN
    # In disposable fixture ONLY: three explicit build-time substitutions,
    # no runtime trust bypass, no weakened schema or canonical store check.
    p=dst/'channel_entry.py';s=p.read_text()
    oldurl="URL='https://raw.githubusercontent.com/julioayusoalende-hue/AyusOS-NixOS/rc4-testing-channel'"
    assert s.count(oldurl)==1 and s.count('ENABLED=False')==1
    p.write_text(s.replace(oldurl,f"URL={URL!r}").replace('ENABLED=False','ENABLED=True'))
    p=dst/'hp_discovery_repair.py';s=p.read_text()
    assert s.count(PIN)==1
    p.write_text(s.replace(PIN,sha(STATE/'signer.pem')))
    shutil.copyfile(STATE/'signer.pem',dst/'original-public.pem')
    print('LAB_ONLY_BUILD_TIME_PIN_URL_ENABLED_SUBSTITUTIONS',sha(STATE/'signer.pem'),flush=True)
def snapshot(root):
    root=Path(root)
    return {str(p.relative_to(root)):sha(p) for p in sorted(root.rglob('*')) if p.is_file() and not p.is_symlink()}
def selected():
    return dict(profile=str(Path('/nix/var/nix/profiles/system').resolve(strict=True)),booted=str(Path('/run/booted-system').resolve(strict=True)),bootId=Path('/proc/sys/kernel/random/boot_id').read_text().strip())
def stage_bootstrap():
    guard()
    assert sha(SRC/'ayusos/modules/peripherals.nix')==OLD
    assert not (SRC/'ayusos/rc4-testing-profile').exists()
    assert not (SRC/'lab-ca.pem').exists()
    assert not (STATE/'signer.key').exists()
    # Synthetic fixture setup, not a production/bootstrap installer.
    keygen()
    baseline=snapshot(SRC); before=selected();assert before['profile']==before['booted']
    stage=STATE/'bootstrap-source'
    shutil.copytree(SRC,stage,symlinks=True)
    dst=stage/'ayusos/rc4-testing-profile'
    extract_channel(dst)
    p=stage/'ayusos-profile.nix';s=p.read_text()
    needle='    ./ayusos/modules/maintenance.nix\n'
    assert s.count(needle)==1
    p.write_text(s.replace(needle,needle+'    ./ayusos/rc4-testing-profile/rc4-testing-profile.nix\n'))
    shutil.copyfile(STATE/'ca.pem',stage/'lab-ca.pem')
    (stage/'lab-ca.pem').chmod(0o644)
    p=stage/'lab.nix';s=p.read_text()
    needle='  services.displayManager.autoLogin'
    assert s.count(needle)==1
    p.write_text(s.replace(needle,'  security.pki.certificates = [ (builtins.readFile ./lab-ca.pem) ];\n'+needle))
    flake='path:'+str(stage)+'#ayusos'
    run('nixos-rebuild','build','--flake',flake,'--no-write-lock-file',cwd=STATE)
    assert snapshot(SRC)==baseline and selected()==before
    (STATE/'bootstrap.json').write_text(json.dumps(dict(baseline=baseline,staged=snapshot(stage),before=before,new=str((STATE/'result').resolve(strict=True)))))
    print('LAB_BOOTSTRAP_BUILT_NO_MUTATION',flush=True)
def commit_bootstrap():
    guard()
    stage=STATE/'bootstrap-source';record=json.loads((STATE/'bootstrap.json').read_text())
    assert snapshot(SRC)==record['baseline'] and snapshot(stage)==record['staged'] and selected()==record['before']
    assert sha(SRC/'ayusos/modules/peripherals.nix')==OLD
    flake='path:'+str(stage)+'#ayusos'
    # Admin-approved synthetic opt-in, reviewed files only.
    for rel in ('ayusos/rc4-testing-profile','ayusos-profile.nix','lab-ca.pem','lab.nix'):
        a,b=stage/rel,SRC/rel
        if a.is_dir():shutil.copytree(a,b)
        else:shutil.copyfile(a,b);b.chmod(0o644)
    run('nixos-rebuild','boot','--flake',flake,'--no-write-lock-file',cwd=STATE)
    assert sha(SRC/'ayusos/modules/peripherals.nix')==OLD
    after=selected();assert after['profile']==record['new'] and after['booted']==record['before']['booted'] and after['bootId']==record['before']['bootId']
    print('LAB_BOOTSTRAP_NEXT_BOOT_PREPARED_NO_RESTART',flush=True)
def sign_feed(sequence, approved=True, corrupt=False):
    guard()
    now=int(time.time())
    source=SRC/'ayusos/rc4-testing-profile'
    assert sha(SRC/'ayusos/modules/peripherals.nix') in (OLD,NEW)
    with tarfile.open(ARCHIVE,'r:gz') as t:payload=t.extractfile('repaired.nix').read()
    assert hashlib.sha256(payload).hexdigest()==NEW
    obj=dict(schemaVersion=1,product='AyusOS-NixOS',channel='RC4-TESTING',commit='c6d8bb7032ac46c48180971c85aa25b8de5eee91',
             sequence=sequence,issuedAt=now,expiresAt=now+3600,approved=approved,action='repair-printing',
             lockSha256=sha(SRC/'flake.lock'),catalogSha256=sha(SRC/'ayusos/config/managed-packages.json'),
             files=[dict(path='ayusos/modules/peripherals.nix',before=OLD,after=NEW,data=base64.b64encode(payload).decode())])
    feed=STATE/'feed';feed.mkdir(mode=0o700,exist_ok=True)
    (feed/'release.json').write_bytes(json.dumps(obj,sort_keys=True,separators=(',',':')).encode())
    run('openssl','dgst','-sha256','-sign',str(STATE/'signer.key'),'-out',str(feed/'release.sig'),str(feed/'release.json'))
    assert (feed/'release.sig').stat().st_size==384
    if corrupt:
        sig=bytearray((feed/'release.sig').read_bytes());sig[0]^=1
        (feed/'release.sig').write_bytes(sig)
    if not corrupt:
        sys.path.insert(0,str(source))
        import rc4_policy as policy
        try:
            policy.verify((feed/'release.json').read_bytes(),(feed/'release.sig').read_bytes(),
                (STATE/'signer.pem').read_bytes(),trusted_pin=PIN,
                current_lock=(SRC/'flake.lock').read_bytes(),current_catalog=(SRC/'ayusos/config/managed-packages.json').read_bytes(),
                current_profile=(SRC/'ayusos/modules/peripherals.nix').read_bytes())
        except ValueError as exc:
            assert str(exc)=='Clave local distinta',exc
        else:raise RuntimeError('Synthetic key accepted under production pin')
        print('PRODUCTION_PIN_REJECTS_SYNTHETIC_LAB_KEY',flush=True)
    print('LAB_FEED_SEQUENCE',sequence,'CORRUPT',corrupt,'DIGEST',sha(feed/'release.json'),flush=True)
def preflight(sequence, invalid=False):
    """Read-only diagnostic through immutable native source and exact trust, no state writes."""
    guard()
    paths=subprocess.check_output(['nix-store','-qR','/run/current-system'],text=True).splitlines()
    native=[Path(p) for p in paths if p.endswith('-ayusos-rc4-testing-update-source')]
    assert len(native)==1 and native[0].parent==Path('/nix/store')
    assert native[0].resolve(strict=True)==native[0] and native[0].stat().st_uid==0 and not native[0].stat().st_mode&0o022
    sys.path.insert(0,str(native[0]))
    import channel_entry as E
    import update_system as U
    pem=E.common()
    assert E.URL==URL and E.ENABLED is True
    try:
        # Exact HTTPS code and default verification context; no bypass.
        raw,sig=U.download(E.URL)
        print('LAB_NATIVE_PINNED_HTTPS_PASS',sequence,flush=True)
        tx=E.ChannelRepair(E.SOURCE,E.STATE,E.PROFILE,E.BOOTED,E.BOOTID,E.ROOTS)
        snap=tx.tree(E.SOURCE)
        try:
            preview,watermark=tx.authenticate(raw,sig,pem,snapshot=snap)
        except subprocess.CalledProcessError:
            if not invalid:raise
            print('LAB_NATIVE_INVALID_SIGNATURE_REJECT_PASS',flush=True)
            return
        assert not invalid, 'Corrupted signature accepted'
        assert preview['sequence']==watermark['sequence']==sequence
        assert preview['status']=='pending'
        print('LAB_NATIVE_SIGNED_PENDING_READONLY_PASS',sequence,flush=True)
    except Exception as exc:
        # No secrets; fixture inputs only. Capture exception class/message
        # to distinguish TLS, signature, schema, ownership, snapshot and pin.
        print('LAB_NATIVE_PREFLIGHT_ERROR',type(exc).__name__,str(exc)[:240],flush=True)
        raise
def dialog_context():
    """Observe actual foreground consent process; no action/no mutation."""
    guard()
    from dialog_identity import active_window,window_pid,zenity_from_gui,verify_process
    def prop(*args):
        return subprocess.check_output(['runuser','-u','rc4lab','--','env','HOME=/home/rc4lab',
            'DISPLAY=:0','XAUTHORITY=/home/rc4lab/.Xauthority','LC_ALL=C.UTF-8','xprop',*args],
            text=True,timeout=10)
    windows=prop('-root','_NET_ACTIVE_WINDOW')
    wid=active_window(windows)
    pid=window_pid(prop('-id',wid,'_NET_WM_PID','_NET_WM_NAME','WM_CLASS'))
    proc=Path('/proc')/str(pid)
    paths=subprocess.check_output(['nix-store','-qR','/run/current-system'],text=True).splitlines()
    native=[Path(p) for p in paths if p.endswith('-ayusos-rc4-testing-gui')]
    assert len(native)==1 and native[0].parent==Path('/nix/store')
    gui=native[0];zenity=zenity_from_gui(gui.read_text())
    exe=Path(os.readlink(proc/'exe'))
    def info(p):
        values=dict(line.split(':',1) for line in (p/'status').read_text().splitlines() if ':' in line)
        ids=[int(x) for x in values['Uid'].split()]
        assert ids==[1000]*4
        args=(p/'cmdline').read_bytes().rstrip(bytes([0])).decode('utf-8').split(chr(0))
        return int(values['PPid']),args
    ppid,args=info(proc)
    parent=Path('/proc')/str(ppid);_,parent_args=info(parent)
    immutable=all(p.resolve(strict=True)==p and p.stat().st_uid==0 and not p.stat().st_mode&0o022
                  for p in (gui,zenity,exe))
    mode=verify_process(exe=str(exe),argv=args,uid=1000,parent_uid=1000,parent_argv=parent_args,
        zenity=zenity,gui_path=gui,root_owned_readonly=immutable)
    # Check same foreground window at end; call again for second fresh frame.
    assert active_window(prop('-root','_NET_ACTIVE_WINDOW'))==wid
    assert (proc/'cmdline').read_bytes().rstrip(bytes([0])).decode('utf-8').split(chr(0))==args
    print('LAB_NATIVE_FOREGROUND_ZENITY_CONTEXT_PASS',wid,pid,mode,flush=True)
def report_state():
    guard()
    state = selected()
    rows=snapshot(SRC)
    state["sourceDigest"]=hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    state["otherSourceDigest"]=hashlib.sha256(json.dumps({k:v for k,v in rows.items() if k!="ayusos/modules/peripherals.nix"},sort_keys=True,separators=(",",":")).encode()).hexdigest()
    state["peripherals"]=sha(SRC/'ayusos/modules/peripherals.nix')
    state["journal"]=(Path('/var/lib/ayusos/rc4-testing-profile-transaction/transaction.json')).exists()
    wm=Path('/var/lib/ayusos/rc4-testing-watermark.json')
    state['watermark']=json.loads(wm.read_text()) if wm.exists() else None
    print("LAB_STATE="+json.dumps(state,sort_keys=True,separators=(",",":")))
def serve():
    guard()
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in ('/rc4-testing/release.json','/rc4-testing/release.sig'):
                self.send_error(404);return
            data=(STATE/'feed'/Path(self.path).name).read_bytes()
            self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    server=http.server.ThreadingHTTPServer(('127.0.0.1',18443),Handler)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(STATE/'https.pem',STATE/'https.key')
    server.socket=ctx.wrap_socket(server.socket,server_side=True)
    server.serve_forever()
if __name__=='__main__':
    phase=sys.argv[1]
    if phase=='bootstrap-stage' and not sys.argv[2:]:stage_bootstrap()
    elif phase=='bootstrap-commit' and sys.argv[2:]==['SYNTHETIC_LAB_OPT_IN']:commit_bootstrap()
    elif phase=='feed':sign_feed(int(sys.argv[2]),approved='pending' not in sys.argv[3:],corrupt='corrupt' in sys.argv[3:])
    elif phase=='preflight':preflight(int(sys.argv[2]),invalid='invalid' in sys.argv[3:])
    elif phase=='dialog-context':dialog_context()
    elif phase=='serve':serve()
    elif phase=='state':report_state()
    else:raise SystemExit('Unknown lab phase')
