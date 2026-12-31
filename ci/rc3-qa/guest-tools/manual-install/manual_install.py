#!/usr/bin/env python3
"""Exact RC3 profile manual fallback in a NEW guarded disposable VM, not Calamares."""
import argparse, ast, hashlib, importlib.util, json, os, re, shutil, signal, stat
import subprocess as sp
import tempfile, time, sys, types
from pathlib import Path

HERE=Path(__file__).resolve().parent
COMMIT='ffbd2a7b0ec6a59d000a76e220884c0c3fe43f43'
ROOT=Path('/mnt/rc3-manual-target')
MAIN='/dev/vda'
SECOND='/dev/vdb'
MAPPER='rc3manual'
MAPPED='/dev/mapper/'+MAPPER
SUBVOLS={'/':'@','/home':'@home','/nix':'@nix','/var/log':'@log','/var/cache':'@cache','/var/lib/ayusos/factory':'@factory'}
DISK_PASSWORD=b'Rc3DiskOnly8w9'
USER_PASSWORD=b'Rc3LabOnly4v7'
TOOLS={'sfdisk':'util-linux','cryptsetup':'cryptsetup','mkfs.vfat':'dosfstools','mkfs.btrfs':'btrfs-progs','nixos-install':'nixos-install','nixos-enter':'nixos-enter','nixos-generate-config':'nixos-generate-config'}
BASELINE=None

def require(cond,msg):
    if not cond: raise RuntimeError(msg)

def mark(name,**info):
    print(name,json.dumps(info,sort_keys=True),flush=True)

def resolve_tool(name):
    exe=shutil.which(name)
    if exe: return exe
    pkg=TOOLS.get(name)
    require(pkg is not None,'Missing tool: '+name)
    paths=sp.check_output(['nix-store','-qR',str(Path('/run/current-system').resolve())],text=True).splitlines()
    hits=set()
    for path in paths:
        if re.fullmatch(r'/nix/store/[a-z0-9]{32}-'+re.escape(pkg)+r'(?:-[^/]+)?',path):
            for d in ('bin','sbin'):
                p=Path(path)/d/name
                if p.is_file() and os.access(p,os.X_OK): hits.add(str(p.resolve()))
    require(len(hits)==1,'Required exact closure tool missing/ambiguous: '+name)
    return hits.pop()

def run(*args,timeout=120,capture=False,data=None,check=True):
    cmd=[str(a) for a in args]
    cmd[0]=resolve_tool(cmd[0])
    with sp.Popen(cmd,stdin=sp.PIPE if data is not None else sp.DEVNULL,
                  stdout=sp.PIPE if capture else None,
                  start_new_session=True) as proc:
        try: stdout,_=proc.communicate(input=data,timeout=timeout)
        except sp.TimeoutExpired:
            os.killpg(proc.pid,signal.SIGKILL);proc.wait()
            raise RuntimeError('Timed out: '+Path(cmd[0]).name) from None
        if check: require(proc.returncode==0,'Failed: '+Path(cmd[0]).name+' rc='+str(proc.returncode))
        return (proc.returncode,stdout or b'')

def out(*args,timeout=120):
    return run(*args,timeout=timeout,capture=True)[1].decode().strip()

def digest(path):
    with open(path,'rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def validate_disk_rows(rows,edition):
    disks=[(r['name'],r.get('serial')) for r in rows if r['type']=='disk']
    expected=[('vda','ayusos-rc3-'+edition+'-main'),('vdb','ayusos-rc3-'+edition+'-bak')]
    require(sorted(disks)==sorted(expected),'Unexpected/missing lab disk serial; refusal')
    return expected

def current_disks(edition):
    return validate_disk_rows(json.loads(out('lsblk','-J','-d','-o','NAME,TYPE,SERIAL'))['blockdevices'],edition)

def guard(edition,fresh=False):
    require(os.geteuid()==0,'Root in disposable guest required')
    require(out('systemd-detect-virt') in ('qemu','kvm'),'Not a disposable QEMU guest')
    require(Path('/sys/firmware/efi').is_dir(),'UEFI required')
    release=Path('/etc/os-release').read_text()
    require(re.search(r'^AYUSOS_RELEASE="?RC3-TESTING"?$',release,re.M),'Wrong release')
    require(re.search(r'^ID="?ayusos"?$',release,re.M),'Wrong distro')
    require(Path('/etc/ayusos/live').read_text().strip()=='RC3-TESTING','Not exact RC3 Live marker')
    expected=current_disks(edition)
    require(out('blockdev','--getsize64',MAIN)==str(64*1024**3),'Unexpected main size')
    require(out('blockdev','--getsize64',SECOND)==str(4*1024**3),'Unexpected secondary size')
    require(not out('lsblk','-nrpo','MOUNTPOINT',SECOND).strip(),'Secondary mounted')
    if fresh:
        for device in (MAIN,SECOND):
            require(out('lsblk','-nrpo','NAME',device).splitlines()==[device],'Not a fresh disk; refuse any wipe')
            require(not out('lsblk','-nrpo','MOUNTPOINT',device).strip(),'Disk mounted')
            require(not out('wipefs','-n',device).strip(),'Existing signatures; refuse any wipe')
        require(not ROOT.exists() and not Path(MAPPED).exists(),'Existing target or mapping')
    return expected

def manifest():
    data=json.loads((HERE/'ffbd2a7-source.json').read_text())
    require(data['commit']==COMMIT and data['tree']=='c09c146e26f827acadc6ebbd91766c417108c756','Wrong embedded source manifest')
    return data['files']

def verify_source(payload,entries):
    """Check all exact Git tracked byte/content identities, including symlink text."""
    payload=Path(payload)
    require(payload.is_dir() and not payload.is_symlink(),'Invalid source payload')
    for name,record in entries.items():
        relative=Path(name)
        require(not relative.is_absolute() and '..' not in relative.parts,'Unexpected source path')
        p=payload/relative
        require(p.parent.resolve().is_relative_to(payload.resolve()),'Source parent escapes payload')
        if record['mode']=='120000':
            require(p.is_symlink(),'Expected symlink: '+name)
            value=os.fsencode(os.readlink(p))
            actual=hashlib.sha256(value).hexdigest()
        else:
            require(p.is_file() and not p.is_symlink(),'Expected regular source file: '+name)
            actual=digest(p)
            require(bool(p.stat().st_mode & stat.S_IXUSR)==(record['mode']=='100755'),'Source execute bit mismatch: '+name)
        require(actual==record['sha256'],'Source bytes mismatch: '+name)

def extract_payload(maintext):
    tree=ast.parse(maintext)
    calls=[x for x in ast.walk(tree) if isinstance(x,ast.Call) and isinstance(x.func,ast.Name) and x.func.id=='prepare_target']
    require(len(calls)==1 and len(calls[0].args)==3,'Unexpected prepare_target call shape')
    arg=calls[0].args[2]
    require(isinstance(arg,ast.Constant) and isinstance(arg.value,str),'Nonliteral source payload')
    require(re.fullmatch(r'/nix/store/[a-z0-9]{32}-[^/]+',arg.value),'Payload not a fixed Nix store path')
    return Path(arg.value)

def exact_helper():
    closure=out('nix-store','-qR',str(Path('/run/current-system').resolve())).splitlines()
    entries=manifest();hits=[]
    for path in closure:
        if 'calamares-nixos-extensions-' not in Path(path).name: continue
        target=Path(path)/'lib/calamares/modules/nixos/ayusos_target.py'
        if target.is_file() and (target.parent/'main.py').is_file(): hits.append(target)
    require(len(hits)==1,'Exact Calamares helper missing or ambiguous')
    helper=hits[0];payload=extract_payload((helper.parent/'main.py').read_text())
    require(str(payload) in closure,'Source payload not in exact Live closure')
    verify_source(payload,entries)
    patched=helper.read_text()
    # The only expected modification to the copied helper is PCI database path substitution.
    normalized,n=re.subn(r'/nix/store/[a-z0-9]{32}-hwdata-[^/\s\']+/share/hwdata/pci.ids','@AYUSOS_PCI_IDS@',patched)
    require(n==1 and normalized.encode()==(payload/'installer/target.py').read_bytes(),'Unexpected installer helper bytes')
    spec=importlib.util.spec_from_file_location('rc3_target_exact',helper)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    require(module.BTRFS_SUBVOLUMES==SUBVOLS,'Unexpected exact subvolume layout')
    require(json.loads((payload/'config/testing-channel.json').read_text()) is None,'Production trust unexpectedly configured')
    mark('RC3_MANUAL_EXACT_SOURCE_PASS',commit=COMMIT,tracked=len(entries),lock=digest(payload/'flake.lock'),helper=digest(helper))
    provision=helper.parent.parent/'ayusos-default-flatpaks/main.py'
    require(provision.is_file(),'Exact provision module absent')
    normalized=provision.read_text()
    for package,exe,token in [('coreutils','timeout','@AYUSOS_TIMEOUT@'),('nixos-enter','nixos-enter','@AYUSOS_NIXOS_ENTER@')]:
        pattern=r'/nix/store/[a-z0-9]{32}-'+package+r'(?:-[^/\s"\']+)?/bin/'+exe
        normalized,count=re.subn(pattern,token,normalized)
        require(count==1,'Unexpected provision wrapper path: '+exe)
    require(normalized.encode()==(payload/'installer/modules/ayusos-default-flatpaks/main.py').read_bytes(),'Provision module bytes differ')
    return module,payload,provision

def manual_provision(filename):
    # This function is not Calamares. The exact module's provision(root)
    # does not consult libcalamares; only its run() entrypoint uses it.
    # A dummy module is used solely to allow the exact helper import.
    require('libcalamares' not in sys.modules,'Unexpected live Calamares module')
    sys.modules['libcalamares']=types.ModuleType('libcalamares')
    try:
        spec=importlib.util.spec_from_file_location('rc3_manual_provision_exact',filename)
        provision=importlib.util.module_from_spec(spec);spec.loader.exec_module(provision)
        try:
            ok=provision.provision(ROOT)
        except (OSError,ValueError,TypeError,sp.SubprocessError) as error:
            mark('RC3_MANUAL_PROVISION_DEFERRED',reason=type(error).__name__)
            ok=False
        state=ROOT/'var/lib/ayusos'
        require(bool(ok)==(state/'default-flatpaks-installed').is_file(),'Manual provision completion marker mismatch')
        mark('RC3_MANUAL_PROVISION_COMPLETE' if ok else 'RC3_MANUAL_PROVISION_PENDING',calamares=False,
             pending=(state/'default-flatpaks-pending').is_file())
        return ok
    finally:
        del sys.modules['libcalamares']

def build_config(hardware,uuid):
    require(re.fullmatch(r'[0-9a-fA-F-]{36}',uuid),'Invalid LUKS UUID')
    # Generated hardware config may have exactly our existing crypt mapping.
    names=re.findall(r'boot\.initrd\.luks\.devices\.(?:"([^"]+)"|([a-zA-Z0-9_-]+))',hardware)
    names=[a or b for a,b in names]
    require(not names or set(names)=={MAPPER},'Unexpected generated LUKS mapping')
    require('/dev/vdb' not in hardware and 'RC3BACKUP' not in hardware,'Secondary referenced in target config')
    luks='' if names else f'boot.initrd.luks.devices.{MAPPER}.device = "/dev/disk/by-uuid/{uuid}";'
    if names: require(uuid in hardware,'Generated LUKS UUID differs')
    return '''{ config, lib, pkgs, ... }: {
  imports = [ ./hardware-configuration.nix ./ayusos-profile.nix ];
  boot.loader.grub.enable = true;
  boot.loader.grub.efiSupport = true;
  boot.loader.grub.device = "nodev";
  boot.loader.efi.canTouchEfiVariables = true;
  '''+luks+'''
  networking.hostName = "rc3test";
  networking.networkmanager.enable = true;
  i18n.defaultLocale = "es_ES.UTF-8";
  time.timeZone = "Europe/Madrid";
  services.xserver.xkb.layout = "es";
  console.keyMap = "es";
  users.users.rc3test = { isNormalUser = true; extraGroups = [ "wheel" "networkmanager" ]; };
  system.stateVersion = "26.11";
}
'''

def install(edition):
    guard(edition,True)
    module,payload,provision=exact_helper()
    before=digest(SECOND);mark('RC3_MANUAL_SECONDARY_BEFORE',sha256=before)
    # Re-check all identities immediately before partitioning. No prior GUI disk allowed.
    guard(edition,True)
    mounted=[];opened=False
    try:
        # Keep the primary ESP 2 GiB and LUKS2 remainder exactly as installer recipe.
        # sfdisk accepts size suffix, so the 2 GiB size is independent of sector size.
        run('sfdisk','--wipe','always',MAIN,data=b'label: gpt\nunit: sectors\nsize=2GiB, type=U\ntype=L\n')
        run('udevadm','settle')
        for _ in range(20):
            if Path('/dev/vda1').exists() and Path('/dev/vda2').exists():break
            time.sleep(1)
        require(Path('/dev/vda1').exists() and Path('/dev/vda2').exists(),'Missing expected primary partitions')
        require(current_disks(edition)[0][0]=='vda','Disk identity changed')
        run('mkfs.vfat','-F','32','-n','EFI','/dev/vda1')
        # Password only on stdin/root-only tmpfs; none in argv/logs.
        require(out('findmnt','-n','-o','FSTYPE','-T','/run')=='tmpfs','Expected private tmpfs')
        with tempfile.TemporaryDirectory(prefix='rc3-lab-',dir='/run') as temp:
            key=Path(temp)/'key'; fd=os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'wb') as stream:stream.write(DISK_PASSWORD)
            run('cryptsetup','luksFormat','--type','luks2','--batch-mode','--key-file',key,'/dev/vda2',timeout=300)
            run('cryptsetup','open','--key-file',key,'/dev/vda2',MAPPER,timeout=120);opened=True
        run('mkfs.btrfs','-f','-L','ayusos-root',MAPPED,timeout=300)
        ROOT.mkdir(mode=0o700)
        run('mount','-t','btrfs','-o','subvolid=5',MAPPED,ROOT);mounted.append(ROOT)
        for subvolume in SUBVOLS.values():run('btrfs','subvolume','create',ROOT/subvolume)
        run('umount',ROOT);mounted.remove(ROOT)
        for mountpoint,subvol in SUBVOLS.items():
            dest=ROOT if mountpoint=='/' else ROOT/mountpoint.lstrip('/')
            dest.mkdir(parents=True,exist_ok=True)
            run('mount','-t','btrfs','-o','subvol='+subvol+',noatime,compress=zstd:1',MAPPED,dest)
            mounted.append(dest)
        boot=ROOT/'boot';boot.mkdir(exist_ok=True)
        run('mount','-t','vfat','-o','fmask=0077,dmask=0077','/dev/vda1',boot);mounted.append(boot)
        run('nixos-generate-config','--root',ROOT,timeout=300)
        cfg=ROOT/'etc/nixos'
        module.prepare_target(ROOT,'plasma6' if edition=='kde' else 'xfce',payload)
        hw=cfg/'hardware-configuration.nix'
        fixed=module.fix_hardware_subvolumes(hw.read_text());hw.write_text(fixed)
        uuid=out('cryptsetup','luksUUID','/dev/vda2')
        (cfg/'configuration.nix').write_text(build_config(fixed,uuid))
        original_lock=digest(cfg/'flake.lock')
        require(json.loads((cfg/'flake.lock').read_text())['nodes']['nixpkgs']['locked']==json.loads((payload/'flake.lock').read_text())['nodes']['nixpkgs']['locked'],'Pinned lock mismatch')
        require(json.loads((cfg/'ayusos/config/testing-channel.json').read_text()) is None,'Wrong trust config')
        mark('RC3_MANUAL_INSTALL_BEGIN',edition=edition,commit=COMMIT,lock=original_lock)
        # Exact upstream patched CLI. Nix gets only locked input and verified substitutes.
        run('nixos-install','--root',ROOT,'--no-root-passwd','--no-channel-copy','--flake',str(cfg)+'#ayusos',timeout=4800)
        require(digest(cfg/'flake.lock')==original_lock,'Installer unexpectedly changed flake.lock')
        run('nixos-enter','--root',ROOT,'--','/nix/var/nix/profiles/system/sw/bin/chpasswd',data=b'rc3test:'+USER_PASSWORD+b'\n',timeout=120)
        require((ROOT/'home/rc3test').is_dir(),'Synthetic account home missing')
        # Actual exact target provision helper, manually invoked (never a GUI gate).
        provisioned=manual_provision(provision)
        # Match exact factory snapshot backend, not the Calamares job sequence.
        run('ayusos-factory-backend','capture','--root',ROOT,timeout=600)
        require((ROOT/'var/lib/ayusos/factory/manifest.json').is_file(),'Factory baseline missing')
        require(provisioned==(ROOT/'var/lib/ayusos/factory/root/var/lib/ayusos/default-flatpaks-installed').is_file(),'Factory capture did not preserve manual provision state')
        os.sync()
        mark('RC3_MANUAL_PROFILE_FACTORY_CAPTURE_PASS',edition=edition,lock=original_lock)
    finally:
        for mount in reversed(mounted):
            run('umount',mount,timeout=180)
        if opened:run('cryptsetup','close',MAPPER)
        after=digest(SECOND);require(before==after,'Secondary disk changed')
        mark('RC3_MANUAL_SECONDARY_INTACT_PASS',sha256=after)
    mark('RC3_MANUAL_INSTALL_COMPLETE',edition=edition,commit=COMMIT,calamares=False,flatpak_preinstall_gate=False,manual_provision_completed=provisioned)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('edition',choices=('kde','xfce'));p.add_argument('--confirm-fresh-disposable',required=True,choices=('RC3-LAB-ONLY',))
    args=p.parse_args();install(args.edition)
