#!/usr/bin/env python3
"""RC3 synthetic disposable VM-only gates; emit evidence only after verified invariants."""
import argparse
import contextlib
import fcntl
import hashlib
import http.server
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import ssl
import stat
import subprocess as sp
import tempfile
import threading
import time

STATE = Path('/var/lib/ayusos')
PROBE = Path('/var/lib/rc3-security-lab')
BACKUP_PROBE = Path('/var/lib/rc3-security-backup')
PROFILE = Path('/nix/var/nix/profiles/system')
SOURCE = Path('/etc/nixos/ayusos')
USER = 'rc3test'
SECOND = 'rc3extra'
EXTRA_UID = 27123
MAPPER = '/dev/mapper/rcvm'
MAIN = '/dev/vda'
SECONDARY = '/dev/vdb'
CHANNEL = 'RC3-TESTING'
COMMIT = 'ffbd2a7b0ec6a59d000a76e220884c0c3fe43f43'
GATES = ('uefi','luks2','rollback','two-disks','recovery-keep','recovery-erase','resume','offline','bazaar','office','chromium-theme','auto-update','notification','external-backup','printing','scanner','thunderbird-es','smb','flatpak-default-apps')
KDE = ('plasma-panel','plasma-animations','dolphin-defaults')
XFCE = ('xfce-panel',)
EXPECTED_DISKS = None
# The installer and recovery closures may carry these tools without linking
# them into systemPackages. Never fetch a replacement or inspect host paths.
CLOSURE_TOOLS = {'cryptsetup':'cryptsetup', 'mkfs.vfat':'dosfstools',
                 'mkfs.ext4':'e2fsprogs','sfdisk':'util-linux',
                 'useradd':'shadow','runuser':'util-linux'}

def require(condition, msg):
    if not condition: raise RuntimeError(msg)

def run(*args, check=True, **kw):
    cmd=[str(x) for x in args]
    if cmd[0] in CLOSURE_TOOLS and not shutil.which(cmd[0]):
        store=sp.run(['nix-store','--query','--requisites',str(Path('/run/current-system').resolve())],
                     stdout=sp.PIPE,text=True,check=True).stdout.splitlines()
        package=CLOSURE_TOOLS[cmd[0]]
        candidates=set()
        for path in store:
            if re.fullmatch(r'/nix/store/[a-z0-9]{32}-'+re.escape(package)+r'-[^/]+',path):
                for folder in ('bin','sbin'):
                    exe=Path(path)/folder/cmd[0]
                    if exe.is_file() and os.access(exe,os.X_OK): candidates.add(str(exe.resolve()))
        require(len(candidates)==1,'Required exact closure tool missing/ambiguous: '+cmd[0])
        cmd[0]=candidates.pop()
    return sp.run(cmd, check=check, **kw)

def out(*args):
    return run(*args, stdout=sp.PIPE, text=True).stdout.strip()

def sha_bytes(data): return hashlib.sha256(data).hexdigest()
def digest(path):
    with open(path,'rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def mark(name, **fields):
    print(name, json.dumps(fields,sort_keys=True), flush=True)

def get_serial(dev):
    return out('lsblk','-dn','-o','SERIAL',dev)

def closure_path(wrapper):
    p = Path(wrapper).resolve(strict=True)
    require(p.is_file() and str(p).startswith('/nix/store/'), 'Wrapper not in Nix closure')
    content = p.read_text()
    dirs = re.findall(r'(/nix/store/[a-z0-9]{32}-[^:\s"\']+/bin)',content)
    os.environ['PATH'] = ':'.join(dict.fromkeys(dirs + [os.environ['PATH']]))
    return content

def updater_wrapper():
    text = out('systemctl','show','-p','ExecStart','--value','ayusos-update.service')
    m=re.search(r'path=(/nix/store/[^ ;]+/bin/ayusos-update)',text)
    require(m is not None,'No exact updater service entrypoint')
    return m.group(1)

def factory_module():
    script = closure_path(shutil.which('ayusos-factory-backend'))
    m=re.search(r'exec python3 (/nix/store/[^\s]+-factory_reset\.py)',script)
    require(m is not None,'No exact factory backend')
    path=Path(m.group(1))
    mark('FACTORY_CODE_SHA256',sha256=digest(path))
    spec=importlib.util.spec_from_file_location('factory',path)
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

def update_module():
    script=closure_path(updater_wrapper())
    m=re.search(r'exec python3 -I (/nix/store/[^\s]+-update_system\.py)',script)
    require(m is not None,'No exact signed updater backend')
    path=Path(m.group(1))
    require(path.read_bytes()==(SOURCE/'scripts/update_system.py').read_bytes(),'Installed updater source mismatch')
    mark('UPDATE_CODE_SHA256',sha256=digest(path))
    spec=importlib.util.spec_from_file_location('update_system',path)
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    require(mod.CURRENT_CHANNEL==CHANNEL,'Wrong updater channel')
    return mod

def guard(edition, live):
    global EXPECTED_DISKS
    require(os.geteuid()==0,'Root in disposable VM required')
    require(out('systemd-detect-virt') in ('kvm','qemu'),'Not a QEMU/KVM VM')
    require(Path('/sys/firmware/efi').is_dir(),'UEFI required')
    text=Path('/etc/os-release').read_text()
    require(re.search(r'^AYUSOS_RELEASE="?RC3-TESTING"?$',text,re.M),'Not an RC3 guest')
    require(re.search(r'^ID="?ayusos"?$',text,re.M),'Not AyusOS')
    require(Path('/etc/ayusos/live').exists()==live,'Wrong live/installed mode')
    disks=[]
    for row in json.loads(out('lsblk','-J','-d','-o','NAME,TYPE,SERIAL'))['blockdevices']:
        if row['type']=='disk': disks.append((row['name'],row['serial']))
    expected=[('vda','ayusos-rc3-'+edition+'-main'),('vdb','ayusos-rc3-'+edition+'-bak')]
    require(sorted(disks)==sorted(expected),'Unexpected or missing disk serial: refusing')
    require(get_serial(MAIN)==expected[0][1] and get_serial(SECONDARY)==expected[1][1],'Disk serial changed')
    require(out('blockdev','--getsize64',MAIN)==str(64*1024**3),'Unexpected primary disk size')
    require(out('blockdev','--getsize64',SECONDARY)==str(4*1024**3),'Unexpected secondary disk size')
    EXPECTED_DISKS=expected
    if live:
        require('ayusos.recovery=1' in Path('/proc/cmdline').read_text().split(),'Recovery flag absent')
        require(Path(MAPPER).exists(),'Unlock only the guarded primary LUKS2 partition before running')
        require('/dev/vda2' in out('lsblk','-s','-nrpo','NAME',MAPPER).splitlines(),'Mapper is not primary disk')
        require('/dev/vdb' not in out('lsblk','-s','-nrpo','NAME',MAPPER).splitlines(),'Wrong mapper device')
    else:
        source=out('findmnt','-n','--nofsroot','-o','SOURCE','/')
        require(out('findmnt','-n','-o','FSTYPE','/')=='btrfs','Root is not Btrfs')
        require('/dev/vda2' in out('lsblk','-s','-nrpo','NAME',source).splitlines(),'Root is not primary disk')
        require(out('findmnt','-n','--nofsroot','-o','SOURCE','/boot')=='/dev/vda1','EFI not primary disk')
        require(Path(SOURCE/'flake.lock').exists(),'Missing installed source')
    require(re.search(r'^Version:\s+2\s*$',out('cryptsetup','luksDump','/dev/vda2'),re.M),'Primary is not LUKS2')
    mark('GUARDED_RC3_GUEST',edition=edition,live=live,disks=expected)

def make_private(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream: stream.write(data); stream.flush(); os.fsync(stream.fileno())

def preflight():
    require(not (Path('/etc/ayusos/testing-channel.json')).exists(),'Production/update channel unexpectedly enabled')
    require(not (Path('/etc/ayusos/update-public.pem')).exists(),'Unexpected trust key')
    require(not (STATE/'update.json').exists(),'Existing update transaction')
    require(not (STATE/'update-sequence-rc3').exists(),'Existing sequence watermark')
    require(not (STATE/'verified-rc3.json').exists(),'Existing verified cache')
    require(PROFILE.resolve()==Path('/run/booted-system').resolve(),'Current generation not booted')
    manifest=json.loads((STATE/'factory/manifest.json').read_text())
    require(Path(manifest['system']).exists(),'Factory generation closure missing')
    require(json.loads((Path('/etc/nixos/flake.lock')).read_text())['nodes']['nixpkgs']['locked']==json.loads((SOURCE/'flake.lock').read_text())['nodes']['nixpkgs']['locked'],'Pinned Nixpkgs differs')
    mark('UEFI_LUKS2_BTRFS_PASS',baseline=manifest['system'])

def profile_state():
    return dict(profile=str(PROFILE.resolve()),booted=str(Path('/run/booted-system').resolve()),
                lock=digest('/etc/nixos/flake.lock'),managed=digest(SOURCE/'config/managed-packages.json'),
                sequence=(STATE/'update-sequence-rc3').read_text() if (STATE/'update-sequence-rc3').exists() else None,
                journal=(STATE/'update.json').exists())

def notice(): return json.loads((STATE/'update-notice.json').read_text())

def make_manifest(folder,mode,seq):
    now=int(time.time())
    release=dict(channel='RC2-TESTING' if mode=='wrong-channel' else CHANNEL,
                 approved=mode not in ('pending','wrong-channel','expired','reused-sequence'),
                 commit='f'*40 if mode=='reused-sequence' else COMMIT,
                 sequence=seq,issuedAt=now-10,expiresAt=now+7200)
    if mode=='expired': release.update(issuedAt=now-3600,expiresAt=now-1)
    if release['approved']:
        lock=json.loads(Path('/etc/nixos/flake.lock').read_text())['nodes']['nixpkgs']['locked']
        previous=(SOURCE/'config/managed-packages.json').read_bytes()
        require(previous==b'[]\n','Expected clean initial managed catalogue')
        nxt=b'["jq"]\n'
        release.update(previous=lock['rev'],nixpkgs=lock,managed=dict(packages=['jq'],
                      previousSha256=sha_bytes(previous),sha256=sha_bytes(nxt)),images={})
        for edition,extra in [('kde',KDE),('xfce',XFCE)]:
            # NEVER release evidence. Only test the cryptographic signed schema.
            iso=sha_bytes(('SYNTHETIC RC3 UPDATE LAB ONLY '+edition).encode())
            release['images'][edition]=dict(sha256=iso,tests={key:dict(sha256=iso,**{'pass':True},
                evidence=sha_bytes(('SYNTHETIC NO RELEASE EVIDENCE '+edition+' '+key).encode())) for key in GATES+extra})
    raw=(json.dumps(release,sort_keys=True,indent=2)+'\n').encode()
    (folder/'release.json').write_bytes(raw)
    run('openssl','dgst','-sha256','-sign',folder/'sign.key','-out',folder/'release.sig',folder/'release.json')
    if mode=='bad-signature':
        p=folder/'release.sig'; b=p.read_bytes();p.write_bytes(bytes([b[0]^1])+b[1:])

@contextlib.contextmanager
def serve(folder):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            name={'/testing/release.json':'release.json','/testing/release.sig':'release.sig'}.get(self.path)
            if not name: self.send_error(404); return
            data=(folder/name).read_bytes()
            self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
        def log_message(self,*_): pass
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(folder/'tls.pem',folder/'tls.key')
    server.socket=tls.wrap_socket(server.socket,server_side=True)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try: yield f'https://127.0.0.1:{server.server_port}/testing'
    finally: server.shutdown();server.server_close();thread.join()

def invoke_update(expected_success, expected_notice):
    # Clear rate-limiting only in this guarded lab. Verify that each call ran.
    run('systemctl','reset-failed','ayusos-update.service',check=False)
    check=STATE/'check-rc3.json'
    def identity():
        if not check.exists(): return None
        info=check.stat(); return (info.st_ino, info.st_mtime_ns)
    before=identity()
    r=run('systemctl','start','ayusos-update.service',check=False)
    require(identity() is not None and identity()!=before,'Updater did not actually publish a fresh private check record')
    require((r.returncode==0)==expected_success,'Unexpected updater unit result')
    data=notice();require(data['status']==expected_notice,'Unexpected notification: '+str(data))
    mark('UPDATE_CASE_STATUS',expected=expected_notice,result=r.returncode,notice=data)

def update():
    preflight()
    u=update_module()
    run('systemd-ac-power')  # actual AC check, no fake override
    run('systemctl','stop','ayusos-update.timer','ayusos-cleanup.timer',check=False)
    require(not PROBE.exists(),'Lab state already exists')
    PROBE.mkdir(mode=0o700)
    original=profile_state(); (PROBE/'original.json').write_text(json.dumps(original))
    config=Path('/etc/ayusos/testing-channel.json'); pub=Path('/etc/ayusos/update-public.pem')
    drop=Path('/run/systemd/system/ayusos-update.service.d/rc3-lab.conf')
    require(not config.exists() and not pub.exists() and not drop.exists(),'Cannot replace installed trust configuration')
    try:
        # The private signing/TLS keys are created inside this disposable guest only.
        run('openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:2048','-out',PROBE/'sign.key',stdout=sp.DEVNULL,stderr=sp.DEVNULL)
        run('openssl','pkey','-in',PROBE/'sign.key','-pubout','-out',PROBE/'sign.pub')
        run('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=RC3 disposable lab',
            '-addext','subjectAltName=IP:127.0.0.1','-addext','basicConstraints=critical,CA:TRUE',
            '-keyout',PROBE/'tls.key','-out',PROBE/'tls.pem',stdout=sp.DEVNULL,stderr=sp.DEVNULL)
        for key in ('sign.key','tls.key'): (PROBE/key).chmod(0o600)
        make_private(pub,(PROBE/'sign.pub').read_bytes())
        # Preserve normal CA validation for Nix downloads; add only this private loopback cert.
        make_private(PROBE/'ca-plus-lab.pem',Path('/etc/ssl/certs/ca-bundle.crt').read_bytes()+b'\n'+(PROBE/'tls.pem').read_bytes())
        drop.parent.mkdir(parents=True,exist_ok=True)
        make_private(drop,('[Service]\nEnvironment=SSL_CERT_FILE='+str(PROBE/'ca-plus-lab.pem')+'\n').encode())
        run('systemctl','daemon-reload')
        with serve(PROBE) as url:
            make_private(config,json.dumps(dict(channel=CHANNEL,url=url,keySha256=digest(pub),minSequence=2,autoApply=True)).encode())
            for mode,seq,ok,status in [('pending',2,True,'pending'),('wrong-channel',3,False,'error'),
                                        ('expired',4,False,'error'),('bad-signature',5,False,'error'),
                                        ('pending',1,False,'error'),('reused-sequence',2,False,'error')]:
                make_manifest(PROBE,mode,seq)
                invoke_update(ok,status)
                require(profile_state()==original,'Disallowed release changed generation, config or watermark')
                if mode=='pending' and seq==2: cached=digest(STATE/'verified-rc3.json')
                else: require(digest(STATE/'verified-rc3.json')==cached,'Invalid release altered verified cache')
                mark('UPDATE_FAIL_CLOSED_CASE',case=mode,sequence=seq)
        # Simulate unreachable signed endpoint; QMP also tests full link-down separately.
        invoke_update(False,'error');require(profile_state()==original,'Unreachable endpoint changed system')
        require(digest(STATE/'verified-rc3.json')==cached,'Offline altered verified cache')
        mark('UPDATE_SERVER_UNREACHABLE_PASS')
        with serve(PROBE) as url:
            # Rotate only the ephemeral loopback port of the same lab key.
            config.write_text(json.dumps(dict(channel=CHANNEL,url=url,keySha256=digest(pub),minSequence=2,autoApply=True)))
            make_manifest(PROBE,'approved',6)
            invoke_update(True,'prepared-for-boot')
            final=profile_state()
            require(final['profile']!=original['profile'] and final['booted']==original['booted'],'Not a boot-only prepared generation')
            require(final['managed']==sha_bytes(b'["jq"]\n') and final['sequence']=='6' and not final['journal'],'Approved state was not committed')
            require(not (Path('/run/current-system/sw/bin/jq')).exists(),'jq activated before reboot')
            require((PROFILE/'sw/bin/jq').exists(),'Prepared generation lacks jq')
            require(notice()['rebootNeeded'] is True and notice()['rebootTarget']==sha_bytes(os.fsencode(final['profile'])),'Reboot notice not bound to exact selected target')
            (PROBE/'prepared.json').write_text(json.dumps(final))
            mark('RC3_SIGNED_BOOT_ONLY_STAGE_PASS',original=original,prepared=final)
    finally:
        # Remove private keys, leaving ONLY the disposable guest test public key/config
        # until the follow-up recovery/boot test. No production trust is configured.
        for key in ('sign.key','tls.key','release.json','release.sig','tls.pem','sign.pub','ca-plus-lab.pem'): (PROBE/key).unlink(missing_ok=True)
        drop.unlink(missing_ok=True)
        run('systemctl','daemon-reload',check=False)

def boot_verify():
    require(PROBE.is_dir(),'Missing prepared evidence state')
    saved=json.loads((PROBE/'prepared.json').read_text())
    require(PROFILE.resolve()==Path(saved['profile']) and Path('/run/booted-system').resolve()==Path(saved['profile']),'Prepared generation not booted')
    require(Path('/run/current-system/sw/bin/jq').exists(),'jq not activated by optional reboot')
    # Exact recovery service refreshes the boot-specific reboot notification.
    run('systemctl','start','ayusos-update-recover.service')
    require(notice()['rebootNeeded'] is False,'Stale reboot notice after boot')
    mark('RC3_APPROVED_OPTIONAL_REBOOT_PASS',state=profile_state())

def cut_update():
    u=update_module(); old=profile_state()
    require(PROFILE.resolve()==Path('/run/booted-system').resolve() and not old['journal'],'Must boot prepared generation before interruption trial')
    require((SOURCE/'config/managed-packages.json').read_bytes()==b'["jq"]\n','Expected first approved jq state')
    (PROBE/'before-cut.json').write_text(json.dumps(old))
    before=Path('/etc/nixos/flake.lock').read_text()
    original=u.subprocess.run
    def hook(args,**kw):
        result=original(args,**kw)
        if list(args)[:2]==['nixos-rebuild','boot']:
            require(PROFILE.resolve()!=Path(old['profile']) and (STATE/'update.json').exists(),'No activating switch to interrupt')
            os.sync(); mark('READY_RC3_UPDATE_POWER_CUT',profile=str(PROFILE.resolve()));os.kill(os.getpid(),signal.SIGSTOP)
        return result
    run('systemctl','stop','ayusos-update.timer','ayusos-cleanup.timer',check=False)
    u.subprocess.run=hook
    updater=u.Update(channel=u.CURRENT_CHANNEL)
    with (STATE/'maintenance.lock').open('a') as lock:
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        updater.apply(before,7,managed=('["jq"]\n','["jq","tree"]\n'),expected=before,require_ac=True)
    raise RuntimeError('Expected VM power interruption, never normal completion')

def recover_update():
    old=json.loads((PROBE/'before-cut.json').read_text())
    run('systemctl','start','ayusos-update-recover.service')
    got=profile_state()
    for key in ('profile','lock','managed','sequence','journal'):
        require(got[key]==old[key],'Recovery differs: '+key)
    mark('RC3_UPDATE_INTERRUPTED_TRANSACTION_RECOVERED',restored=got)
    # Boot the previous generation once more if the interrupted candidate actually booted.
    # Do NOT claim successful GRUB rollback until the host performs the next real boot.
    if got['booted']!=old['booted']:
        mark('RC3_RECOVERY_NEEDS_BOOT_PRIOR_GENERATION',expected=old['booted'])

def rollback_verify():
    old=json.loads((PROBE/'before-cut.json').read_text()); got=profile_state()
    require(got['booted']==old['booted']==got['profile'],'Previous generation not really booted')
    require(got['lock']==old['lock'] and got['managed']==old['managed'] and not got['journal'],'Rollback config incoherent')
    require(Path('/run/current-system/sw/bin/jq').exists() and not Path('/run/current-system/sw/bin/tree').exists(),'Rolled back tools mismatch')
    for p in (Path('/etc/ayusos/testing-channel.json'),Path('/etc/ayusos/update-public.pem')): p.unlink(missing_ok=True)
    mark('RC3_ROLLBACK_BOOT_PASS',state=got)

def init_secondary():
    require(EXPECTED_DISKS is not None and get_serial(MAIN)==EXPECTED_DISKS[0][1] and get_serial(SECONDARY)==EXPECTED_DISKS[1][1],'Disk identity changed before formatting')
    require(not out('lsblk','-nrpo','MOUNTPOINT',SECONDARY).strip(),'Secondary mounted')
    require(out('lsblk','-nrpo','NAME',SECONDARY).splitlines()==[SECONDARY],'Secondary not fresh: refuse wipe')
    # Guard invoked first: exactly expected virtual serial, no passthrough devices.
    layout='label: gpt\nunit: sectors\nstart=2048, size=131072, type=U\nstart=133120, type=L\n'
    run('sfdisk','--wipe','always',SECONDARY,input=layout,text=True)
    run('udevadm','settle')
    for _ in range(15):
        if Path('/dev/vdb1').exists() and Path('/dev/vdb2').exists(): break
        time.sleep(1)
    for name in ('/dev/vdb1','/dev/vdb2'):
        require(Path(name).exists(),'Secondary partition missing')
    run('mkfs.vfat','-F','32','-n','RC3LABEFI','/dev/vdb1')
    run('mkfs.btrfs','-f','-L','RC3BACKUP','/dev/vdb2')

def backup():
    wrapper=shutil.which('ayusos-backup');require(wrapper,'Installed backup wrapper missing')
    require(not BACKUP_PROBE.exists(),'Backup lab already exists')
    BACKUP_PROBE.mkdir(mode=0o700)
    closure_path(wrapper)
    init_secondary()
    mount=Path('/mnt/rc3-backup');require(not mount.exists(),'Mount path exists')
    mount.mkdir(mode=0o700)
    password=STATE/'secrets/rc3-lab-restic-password'
    make_private(password,secrets.token_urlsafe(32).encode()+b'\n')
    user=Path('/home')/USER
    marker=user/'rc3-restic-probe.txt'
    require(not marker.exists(),'Marker already exists')
    marker.write_text('RC3 synthetic Restic backup proof\n')
    shutil.chown(marker,user=USER)
    expected=digest(marker)
    uuid=out('blkid','-s','UUID','-o','value','/dev/vdb2')
    config=dict(repository=str(mount/'repo'),mountPoint=str(mount),filesystemUUID=uuid,
                passwordFile=str(password),environmentFile=None,initialize=True,pruneManaged=False)
    config['configurationId']=sha_bytes(json.dumps(config,sort_keys=True).encode())
    cfg=BACKUP_PROBE/'backup-config.json'; cfg.write_text(json.dumps(config))
    def attempt(want):
        result=run(wrapper,'run','--config',cfg,check=False)
        require((result.returncode==0)==want,'Backup returned unexpected status')
        status=json.loads((STATE/'backup-status.json').read_text())
        require(status['state']==('ok' if want else 'error'),'Backup status mismatch')
        mark('BACKUP_CASE_STATUS',status=status['state'],message=status['message'])
    try:
        attempt(False); require(not (mount/'repo').exists(),'Backup wrote to unmounted system path')
        run('mount','/dev/vdb2',mount)
        config['filesystemUUID']='00000000-0000-0000-0000-000000000001';cfg.write_text(json.dumps(config))
        attempt(False);require(not (mount/'repo').exists(),'Backup wrote on wrong UUID')
        config['filesystemUUID']=uuid;cfg.write_text(json.dumps(config))
        attempt(True)
        restore=BACKUP_PROBE/'restored';restore.mkdir()
        run('restic','--repo',mount/'repo','--password-file',password,'--no-cache','restore','latest','--target',restore,'--include',str(marker))
        restored=restore/marker.relative_to('/')
        require(restored.is_file() and digest(restored)==expected,'Restored dummy data mismatch')
        mark('RC3_RESTIC_EXTERNAL_BACKUP_RESTORE_PASS',uuid=uuid,sha256=expected)
    finally:
        if os.path.ismount(mount): run('umount',mount)
        password.unlink(missing_ok=True)
        marker.unlink(missing_ok=True)
        cfg.unlink(missing_ok=True)
        mount.rmdir()

def markers():
    require(not Path('/home/rc3extra').exists() and run('getent','passwd',SECOND,check=False,stdout=sp.DEVNULL).returncode!=0,'Secondary account exists')
    run('useradd','-m','-u',str(EXTRA_UID),'-g','users',SECOND)
    for user in (USER,SECOND):
        marker=Path('/home')/user/'rc3-factory-marker.txt'
        require(not marker.exists(),'Marker already exists')
        marker.write_text('RC3 synthetic factory test '+user+'\n');shutil.chown(marker,user=user,group='users');marker.chmod(0o640)
        mark('FACTORY_HOME_MARKER',user=user,uid=marker.stat().st_uid,gid=marker.stat().st_gid,mode=stat.S_IMODE(marker.stat().st_mode),sha256=digest(marker))
    p=Path('/etc/rc3-factory-marker');require(not p.exists(),'Marker exists');p.write_text('synthetic configuration after install\n')
    mark('FACTORY_POSTINSTALL_MARKERS_READY')

def factory_flatpaks():
    baseline = STATE/'factory/root/var/lib/ayusos/default-flatpaks-installed'
    if baseline.is_file():
        require((STATE/'default-flatpaks-installed').is_file(),'Captured default Flatpak completion marker lost')
        for app in ('org.qbittorrent.qBittorrent','org.kde.isoimagewriter'):
            require((STATE/('default-flatpak-'+app+'-installed')).is_file(),'Captured per-app marker missing')
            run('flatpak','info','--system',app,stdout=sp.DEVNULL)
        mark('RC3_FACTORY_PREINSTALLED_FLATPAKS_PRESERVED_PASS')
    else:
        mark('RC3_FACTORY_BASELINE_FLATPAKS_WERE_PENDING',limitation='Do not claim offline preinstall from this baseline')

def verify_keep():
    require(not Path('/etc/rc3-factory-marker').exists(),'System marker unexpectedly preserved')
    require(run('getent','passwd',USER,stdout=sp.DEVNULL,check=False).returncode==0,'Original account missing')
    require(run('getent','passwd',SECOND,stdout=sp.DEVNULL,check=False).returncode!=0,'Added account should be removed')
    for user in (USER,SECOND):
        marker=Path('/home')/user/'rc3-factory-marker.txt'
        require(marker.read_text()=='RC3 synthetic factory test '+user+'\n','Personal marker altered')
        require(stat.S_IMODE(marker.stat().st_mode)==0o640,'Mode altered')
        uid=int(out('id','-u',USER)) if user==USER else EXTRA_UID
        require(marker.stat().st_uid==uid,'Numeric UID altered')
        require(marker.stat().st_gid==int(out('getent','group','users').split(':')[2]),'Numeric GID altered')
        mark('FACTORY_HOME_PRESERVED',user=user,uid=uid,gid=marker.stat().st_gid,mode=stat.S_IMODE(marker.stat().st_mode),sha256=digest(marker))
    require(PROFILE.resolve()==Path(json.loads((STATE/'factory/manifest.json').read_text())['system']),'Factory generation not restored')
    require(Path('/run/booted-system').resolve()==PROFILE.resolve(),'Factory profile not booted')
    factory_flatpaks()
    mark('RC3_FACTORY_KEEP_BOOT_PASS',limitation='Added account removed; admin must restore access using retained numeric IDs')
    # Recreate only the known locked synthetic account with matching UID/GID.
    run('useradd','-M','-u',str(EXTRA_UID),'-g','users','-d','/home/'+SECOND,SECOND)
    require(out('runuser','-u',SECOND,'--','cat','/home/'+SECOND+'/rc3-factory-marker.txt')=='RC3 synthetic factory test '+SECOND,'Recreated account cannot access preserved data')
    mark('RC3_FACTORY_RECREATED_ACCOUNT_ACCESS_PASS',uid=EXTRA_UID)
    Path('/etc/rc3-factory-marker').write_text('second synthetic configuration after keep\n')

def verify_erase():
    for path in ('/etc/rc3-factory-marker','/home/rc3test/rc3-factory-marker.txt','/home/rc3extra'):
        require(not Path(path).exists(),'Erase did not remove marker '+path)
    require(run('getent','passwd',USER,check=False,stdout=sp.DEVNULL).returncode==0,'Original account missing')
    require(run('getent','passwd',SECOND,check=False,stdout=sp.DEVNULL).returncode!=0,'Added account still exists')
    require(PROFILE.resolve()==Path(json.loads((STATE/'factory/manifest.json').read_text())['system']),'Factory generation mismatch')
    require(Path('/run/booted-system').resolve()==PROFILE.resolve(),'Factory profile not booted')
    factory_flatpaks()
    mark('RC3_FACTORY_ERASE_BOOT_PASS')

def wrong_esp():
    f=factory_module(); before=digest(SECONDARY)
    with f.device_mount(MAPPER) as top:
        manifest,devices,pending=f.inspect_recovery(top,'keep-documents')
        require(not pending,'Unexpected pending recovery')
        fake=dict(manifest,boot_uuid=out('blkid','-s','UUID','-o','value','/dev/vdb1'))
        try: f.validate_devices(top,fake)
        except ValueError as exc:
            require('no pertenece' in str(exc),'Wrong refusal reason: '+str(exc)); mark('WRONG_ESP_REFUSAL',message=str(exc))
        else: raise RuntimeError('Incorrect ESP accepted')
    after=digest(SECONDARY);require(before==after,'Secondary disk changed')
    mark('RC3_WRONG_ESP_SECONDARY_INTACT_PASS',sha256=before)

def cut_keep():
    f=factory_module()
    with f.device_mount(MAPPER) as top: before=f.inspect_recovery(top,'keep-documents')
    with f.device_mount(MAPPER,writable=True) as top:
        require(f.inspect_recovery(top,'keep-documents')==before,'Recovery identity changed')
        original=f.exchange_subvolumes
        def hook(active,staged):
            original(active,staged)
            if active.name=='@':
                os.sync();mark('READY_RC3_FACTORY_POWER_CUT_AFTER_ROOT_EXCHANGE');os.kill(os.getpid(),signal.SIGSTOP)
        f.exchange_subvolumes=hook
        f.restore_offline(top,'keep-documents')
    raise RuntimeError('Expected VM power interruption')

def live_restore(mode,resume=False):
    f=factory_module(); before=digest(SECONDARY)
    with f.device_mount(MAPPER) as top:
        manifest,devices,pending=f.inspect_recovery(top,mode)
        require(bool(pending)==resume,'Unexpected transaction state')
    run('ayusos-factory-backend','device-restore','--root',MAPPER,'--mode',mode,'--confirm','RESTABLECER')
    with f.device_mount(MAPPER) as top:
        require(f.pending_mode(top) is None,'Recovery still pending')
        require(f.inspect_recovery(top,mode)[2] is None,'Recovered identity not valid')
    after=digest(SECONDARY);require(before==after,'Secondary disk changed during factory recovery')
    mark('RC3_FACTORY_RESUME_WORKER_PASS' if resume else 'RC3_FACTORY_ERASE_WORKER_PASS',sha256=before)

STAGES={'preflight':preflight,'signed-update':update,'boot-verify':boot_verify,'cut-update':cut_update,
        'recover-update':recover_update,'rollback-verify':rollback_verify,'backup':backup,'markers':markers,
        'verify-keep':verify_keep,'verify-erase':verify_erase,'wrong-esp':wrong_esp,'cut-keep':cut_keep,
        'resume-keep':lambda:live_restore('keep-documents',True),'live-erase':lambda:live_restore('erase-all')}
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('edition',choices=('kde','xfce'));parser.add_argument('stage',choices=STAGES)
    args=parser.parse_args()
    closure_path(shutil.which('ayusos-factory-backend'))
    guard(args.edition,args.stage in ('wrong-esp','cut-keep','resume-keep','live-erase'))
    STAGES[args.stage]()
    mark('RC3_SECURITY_STAGE_COMPLETE',edition=args.edition,stage=args.stage)
