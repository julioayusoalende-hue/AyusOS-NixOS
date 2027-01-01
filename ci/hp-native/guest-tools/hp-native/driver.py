"""Synthetic disposable KVM guest helper exercise; no production key or CLI."""
import json, os, subprocess, sys, time
from pathlib import Path
import hp_discovery_repair as R
ROOT=Path('/var/lib/ayusos/hp-native-lab')
TOOLS=Path(__file__).parent
PROFILE=Path('/nix/var/nix/profiles/system')
BOOTED=Path('/run/booted-system')
BOOTID=Path('/proc/sys/kernel/random/boot_id')

def marker(x): print('HP_NATIVE_'+x,flush=True)
def write(p,v): p.write_bytes(R.json_bytes(v));p.chmod(0o600)
def load(p): return R.load(p.read_bytes())
def repair():
    return R.Repair('/etc/nixos','/var/lib/ayusos',PROFILE,BOOTED,BOOTID,'/nix/var/nix/gcroots',
                   fixture_root=Path('/nix/store'),fixture_key_sha=R.sha((ROOT/'public.pem').read_bytes()))
def prepare_cut():
    assert not ROOT.exists()
    assert not R.ENABLED
    assert not Path('/etc/ayusos/testing-channel.json').exists()
    assert not Path('/etc/ayusos/stable-channel.json').exists()
    assert not Path('/etc/ayusos/live').exists()
    ROOT.mkdir(mode=0o700)
    subprocess.run(['openssl','genpkey','-algorithm','RSA','-out',ROOT/'private.pem','-pkeyopt','rsa_keygen_bits:2048'],
                   check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    subprocess.run(['openssl','pkey','-in',ROOT/'private.pem','-pubout','-out',ROOT/'public.pem'],check=True)
    (ROOT/'private.pem').chmod(0o600)
    write(ROOT/'manifest.json',R.manifest_template(int(time.time())))
    subprocess.run(['openssl','dgst','-sha256','-sign',ROOT/'private.pem','-out',ROOT/'signature',ROOT/'manifest.json'],check=True)
    t=repair();old,generation,bid=t.selected();before=t.source_ok()
    write(ROOT/'baseline.json',dict(old=str(old),generation=generation,bootId=bid,otherSha=t.other_sha(before)))
    # Production key pin still rejects synthetic public key if no fixture override.
    try:R.verify_bundle(ROOT/'manifest.json',ROOT/'signature',ROOT/'public.pem',TOOLS/'peripherals.nix')
    except ValueError: marker('ORIGINAL_PIN_REJECTS_LAB_KEY')
    else: raise AssertionError('Production key pin bypass')
    # Actual native build+boot; cut just before durable committed record.
    original=t.save
    def cut(data,phase):
        if phase=='committed':
            marker('CONTROLLED_EXIT_BEFORE_COMMITTED')
            os._exit(73)
        return original(data,phase)
    t.save=cut
    def explicit_confirm():
        assert R.sha((t.source/R.SOURCE).read_bytes())==R.BEFORE
        assert t.resolved(BOOTED)==str(old) and t.resolved(PROFILE)==str(old)
        marker('ONE_SYNTHETIC_VOLUNTARY_CONFIRMATION_AFTER_NATIVE_BUILD')
        return True
    t.prepare(ROOT/'manifest.json',ROOT/'signature',ROOT/'public.pem',TOOLS/'peripherals.nix',explicit_confirm)
    raise AssertionError('Expected cut')
def preboot():
    t=repair();data=t.authenticated_record();b=load(ROOT/'baseline.json')
    assert data['phase']=='activating' and t.resolved(BOOTED)==b['old'] and t.bootid.read_text().strip()==b['bootId']
    assert t.resolved(PROFILE)==data['new'] and R.sha((t.source/R.SOURCE).read_bytes())==R.AFTER
    assert t.other_sha(t.tree(t.source))==b['otherSha'] and all(p.is_symlink() for p in t.roots)
    marker('ACTUAL_SOURCE_AND_NEXT_BOOT_PREPARED_NO_AUTO_REBOOT')
def adopt():
    t=repair();data=t.authenticated_record();b=load(ROOT/'baseline.json')
    assert t.resolved(BOOTED)==t.resolved(PROFILE)==data['new'] and t.bootid.read_text().strip()!=b['bootId']
    assert t.recover_interrupted(lambda:False)=='cancelled'
    assert t.recover_interrupted(lambda:True)=='committed-after-recovery'
    assert t.other_sha(t.tree(t.source))==b['otherSha']
    marker('VOLUNTARY_NEW_BOOT_RECOVERY_COMMITTED')
def select_old():
    t=repair();data=t.authenticated_record()
    subprocess.run(['nix-env','--profile',PROFILE,'--switch-generation',data['generation']],check=True)
    subprocess.run([str(Path(data['old'])/'bin/switch-to-configuration'),'boot'],check=True)
    assert t.resolved(PROFILE)==data['old'] and t.resolved(BOOTED)==data['new']
    marker('OLD_NEXT_BOOT_EXPLICITLY_SELECTED')
def restored():
    t=repair();data=t.authenticated_record();b=load(ROOT/'baseline.json')
    assert t.resolved(BOOTED)==t.resolved(PROFILE)==data['old']
    assert t.restore_source_after_rollback(lambda:False)=='cancelled'
    assert t.restore_source_after_rollback(lambda:True)=='source-restored'
    assert R.sha((t.source/R.SOURCE).read_bytes())==R.BEFORE
    assert t.other_sha(t.tree(t.source))==b['otherSha'] and all(p.is_symlink() for p in t.roots)
    marker('PREVIOUS_REAL_BOOT_SOURCE_RESTORED_HARDWARE_LOCK_UNCHANGED')
    (ROOT/'private.pem').unlink()
def main():
    phase=sys.argv[1]
    {'prepare-cut':prepare_cut,'preboot':preboot,'adopt':adopt,'select-old':select_old,'restored':restored}[phase]()
if __name__=='__main__':main()
