"""Unsigned disposable RC4 native lab. No production trust or feed."""
import argparse, fcntl, hashlib, json, os, subprocess, sys, time
from pathlib import Path
import stable_policy as P
import stable_update as S
import update_system as U

ROOT=Path('/var/lib/ayusos/stable-native-lab')
SOURCE=Path('/etc/nixos')
STATE=Path('/var/lib/ayusos')
PROFILE=Path('/nix/var/nix/profiles/system')
BOOTED=Path('/run/booted-system')
BOOTID=Path('/proc/sys/kernel/random/boot_id')
IDENTITY=dict(product=P.PRODUCT,id='987.0-STABLE',kind='stable',nixosRelease='26.11',updateChannel=P.CHANNEL)

def payload(x): return json.dumps(x,separators=(',',':')).encode()
def marker(s): print('STABLE_NATIVE_'+s,flush=True)
def write(path,data): path.write_bytes(data); path.chmod(0o600)
def tx(): return S.StableTransaction(SOURCE,STATE,PROFILE,BOOTED,BOOTID,IDENTITY)
def cfg(): return payload(dict(schemaVersion=2,product=P.PRODUCT,productRelease=IDENTITY['id'],
     nixosRelease=IDENTITY['nixosRelease'],channel=P.CHANNEL,url='https://invalid.example/lab',
     keySha256=U.sha((ROOT/'public.pem').read_bytes()),minSequence=1,autoApply=True))
def lockpin(): return P.load((SOURCE/'flake.lock').read_bytes())['nodes']['nixpkgs']['locked']
def signed(seq,approved=True,major=False,tamper=False):
    now=int(time.time())
    release=dict(schemaVersion=2,product=P.PRODUCT,productRelease=IDENTITY['id'],channel=P.CHANNEL,
          approved=approved,commit='d18422e95cee51cef00b6e1bff3e8f5272acf2a3',sequence=seq,
          issuedAt=now-10,expiresAt=now+3600,transition=dict(kind='major' if major else 'maintenance',
              fromNixos='26.11',toNixos='27.05' if major else '26.11'))
    if approved:
        pin=lockpin()
        before=(SOURCE/'ayusos/config/managed-packages.json').read_bytes()
        release.update(previous=pin,nixpkgs=pin,managed=dict(packages=['tree'],
            previousSha256=U.sha(before),sha256=U.sha(b'["tree"]\n')),images={})
        for d in ('kde','xfce'):
            tests=P.BASE_TESTS+P.RC2_TESTS+P.RC3_TESTS+P.STABLE_TESTS
            tests+=P.RC2_KDE_TESTS+('physical-magic-lamp',) if d=='kde' else P.RC3_XFCE_TESTS
            digest=U.sha(('SYNTHETIC LAB ONLY:'+d).encode())
            release['images'][d]=dict(sha256=digest,tests={n:dict(sha256=digest,
                evidence=U.sha(('SYNTHETIC-NOT-PHYSICAL:'+n).encode()),**{'pass':True}) for n in tests})
    raw=payload(release); sig=ROOT/'manifest.sig'
    subprocess.run(['openssl','dgst','-sha256','-sign',ROOT/'private.pem','-out',sig],input=raw,check=True)
    return raw+(b' ' if tamper else b''),sig.read_bytes()
def receive(t,release):
    return S.check_once(t,ROOT/'public.pem',cfg(),download=lambda _:release)
def reject(t,release):
    try: receive(t,release)
    except (ValueError,subprocess.CalledProcessError): return
    raise AssertionError('Expected rejection')
def getfacts(t):
    return dict(booted=t.resolved(t.booted),profile=t.resolved(t.profile),bootId=t.boot_identity(),
        generation=Path(os.readlink(t.profile)).name.split('-')[1])
def facts(name): return P.load((ROOT/name).read_bytes())
def init():
    if ROOT.exists(): raise ValueError('Lab already initialized')
    assert not Path('/etc/ayusos/live').exists()
    assert 'AYUSOS_RELEASE=RC4-DEVELOPMENT' in Path('/etc/os-release').read_text() or 'AYUSOS_RELEASE="RC4-DEVELOPMENT"' in Path('/etc/os-release').read_text()
    assert not Path('/etc/ayusos/testing-channel.json').exists()
    assert not Path('/etc/ayusos/stable-channel.json').exists()
    rc=subprocess.run([sys.executable,str(Path(__file__).with_name('stable_update.py'))],check=False)
    assert rc.returncode!=0
    marker('RC4_ENTRY_REFUSES_INTACT')
    ROOT.mkdir(mode=0o700)
    subprocess.run(['openssl','genpkey','-algorithm','RSA','-out',ROOT/'private.pem','-pkeyopt','rsa_keygen_bits:2048'],
                   check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    subprocess.run(['openssl','pkey','-in',ROOT/'private.pem','-pubout','-out',ROOT/'public.pem'],check=True)
    (ROOT/'private.pem').chmod(0o600)
    # This applies ONLY to disposable installed guest, no feed is configured.
    common=SOURCE/'ayusos/modules/common.nix'
    before=common.read_text()
    needle='system.nixos.extraOSReleaseArgs.AYUSOS_RELEASE = "RC4-DEVELOPMENT";'
    assert before.count(needle)==1
    common.write_text(before.replace(needle,'system.nixos.extraOSReleaseArgs.AYUSOS_RELEASE = "987.0-STABLE";\n  environment.etc."ayusos/release-identity.json".text = '+json.dumps(payload(IDENTITY).decode())+';'))
    # Existing RC4 timer guards remain; synthetic key never in configuration.
    subprocess.run(['nixos-rebuild','boot','--flake','path:/etc/nixos#ayusos','--no-write-lock-file'],check=True)
    marker('SYNTHETIC_BASELINE_PREPARED')
def prepare_cut(t):
    P.verify_generation(Path(t.resolved(t.booted)),IDENTITY)
    assert t.resolved(t.booted)==t.resolved(t.profile)
    write(ROOT/'baseline.json',payload(getfacts(t)))
    assert not t.hold.exists() and not t.journal.exists()
    reject(t,signed(1,tamper=True)); assert not t.cache.exists(); marker('BAD_SIGNATURE_REJECTED')
    reject(t,signed(1,major=True)); assert not t.cache.exists(); marker('MAJOR_APPROVAL_REJECTED')
    assert receive(t,signed(2,approved=False,major=True))=='major-review-required'
    reject(t,signed(1,approved=False)); marker('MAJOR_NOTICE_AND_REPLAY_REJECTED')
    # Genuine OS transaction, deliberate process termination immediately
    # before the prepared marker after committed journal is durable.
    original=U.atomic
    def cut(path,data,*args,**kw):
        if path==t.prepared:
            marker('CONTROLLED_PROCESS_EXIT_AFTER_DURABLE_COMMIT')
            os._exit(73)
        return original(path,data,*args,**kw)
    U.atomic=cut
    receive(t,signed(3))
    raise AssertionError('Expected deliberate exit')
def recover(t):
    data=P.load(t.journal.read_bytes()); assert data['phase']=='committed'
    baseline=facts('baseline.json')
    assert t.boot_identity()==baseline['bootId'] and t.resolved(t.booted)==baseline['booted']
    assert t.resolved(t.profile)!=baseline['profile']
    t.set_trust(ROOT/'public.pem',cfg()); t.recover(); t.refresh_notice()
    assert not t.journal.exists() and t.reboot_info()['rebootNeeded']
    assert int(t.sequence.read_text())==3 and t.managed.read_bytes()==b'["tree"]\n'
    assert all(r.is_symlink() for r in t.root_pair)
    write(ROOT/'target.json',payload(getfacts(t)))
    marker('ACTUAL_TRANSACTION_RECOVERY_NO_AUTO_REBOOT')
def new_boot(t):
    target=facts('target.json')
    assert t.resolved(t.booted)==t.resolved(t.profile)==target['profile']
    assert t.boot_identity()!=target['bootId']
    assert all(r.is_symlink() for r in t.root_pair)
    assert not t.reboot_info()['rebootNeeded']
    P.verify_generation(Path(t.resolved(t.booted)),IDENTITY)
    # Verify actual installed package and current boot changed.
    assert Path('/run/current-system/sw/bin/tree').is_file()
    marker('VOLUNTARY_NEW_BOOT_NATIVE_PACKAGE_PRESENT')
def select(t,which):
    value=facts(which+'.json')
    closure=Path(value['profile']); t.verify_closure(str(closure))
    subprocess.run(['nix-env','--profile',PROFILE,'--switch-generation',value['generation']],check=True)
    subprocess.run([str(closure/'bin/switch-to-configuration'),'boot'],check=True)
    assert t.resolved(t.profile)==str(closure)
    marker('EXPLICIT_'+which.upper()+'_BOOT_SELECTED')
def old_boot(t):
    old=facts('baseline.json')
    assert t.resolved(t.booted)==t.resolved(t.profile)==old['profile']
    assert t.boot_fallback() and not t.reboot_info()['rebootNeeded']
    assert receive(t,signed(4,approved=False))=='rollback-held'
    try: t.confirm_booted(ROOT/'public.pem',cfg())
    except ValueError: pass
    else: raise AssertionError('Rollback must retain GC roots')
    assert t.hold.exists() and all(r.is_symlink() for r in t.root_pair)
    marker('REAL_PRIOR_BOOT_ROLLBACK_HELD')
def confirm(t):
    new_boot(t)
    old=facts('baseline.json')
    t.confirm_booted(ROOT/'public.pem',cfg())
    assert not t.hold.exists() and all(not r.is_symlink() for r in t.root_pair)
    assert (PROFILE.parent/('system-'+old['generation']+'-link')).resolve()==Path(old['profile'])
    marker('CONFIRM_RELEASES_ONLY_AUX_ROOTS')
def main():
    phase=sys.argv[1]
    if phase=='init': init();return
    assert (ROOT/'private.pem').is_file()
    with (STATE/'maintenance.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        t=tx()
        if phase=='prepare-cut': prepare_cut(t)
        elif phase=='recover': recover(t)
        elif phase=='new-boot': new_boot(t)
        elif phase=='select-old': select(t,'baseline')
        elif phase=='old-boot': old_boot(t)
        elif phase=='select-new': select(t,'target')
        elif phase=='confirm': confirm(t)
        else: raise ValueError('Unknown phase')
if __name__=='__main__':main()
