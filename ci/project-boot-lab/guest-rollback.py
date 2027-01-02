"""Disposable installed VM ONLY: signed pre-confirmation rollback.
Neither production authority nor test acceptance of automatic release.
"""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys

GUEST=Path(__file__).resolve().parent
R=Path('/var/lib/ayusos/stable-native-lab')
STATE=Path('/var/lib/ayusos');SOURCE=Path('/etc/nixos/ayusos')
BOOT=Path('/run/booted-system');PROFILE=Path('/nix/var/nix/profiles/system')

def guest():
    s=importlib.util.spec_from_file_location('guest_project',GUEST/'guest-project.py')
    g=importlib.util.module_from_spec(s);s.loader.exec_module(g)
    old=g.load_old();assert old.installed_id()==g.LAB_ID
    return g,old

def protection(g):
    plan=g.read(STATE/'project-epoch-1/plan.json')
    for suffix,target in (('previous',plan['oldClosure']),('candidate',plan['newClosure'])):
        p=Path('/nix/var/nix/gcroots')/('ayusos-project-epoch-1-'+suffix)
        assert p.is_symlink() and p.lstat().st_uid==0 and str(p.resolve(strict=True))==target
    assert g.read(STATE/'stable-protected.json')['kind']=='project'
    assert (STATE/'project-epoch-1/plan.json').is_file()
    return plan

def prepare(g,old):
    before=g.read(R/'project-before.json');prepared=g.read(R/'project-prepared.json')
    assert g.facts()==prepared and prepared['boot']==before['boot'] and prepared['bootId']==before['bootId']
    assert g.read(STATE/'update.json')['phase']=='await-voluntary-boot'
    plan=protection(g);assert plan['newClosure']==prepared['selected'] and plan['oldClosure']==before['boot']
    # Reauthenticate the actual signed bootstrap under the original immutable
    # runtime and distinct synthetic PEM on every invocation, not the prior
    # verified copy. No unverified execution and no forced restart.
    import trusted_tools as T
    pem=g.raw(BOOT.resolve(strict=True)/'etc/ayusos/stable-update-public.pem')
    assert pem==g.raw('/etc/ayusos/stable-update-public.pem')==g.raw(R/'public.pem') and g.sha(pem)!=T.PIN
    python,paths,tools=T.runtime(BOOT.resolve(strict=True))
    work=R/'rollback-authenticated';work.mkdir(mode=0o700)
    code=T.authenticate_copy(R/'project-launcher.py',R/'project-launcher.sig',pem,tools['openssl'],work,expected_pin=g.sha(pem))
    env={'PATH':paths+':'+str(BOOT.resolve()/'sw/bin'),'HOME':'/root','LANG':'C.UTF-8','TERM':'linux'}
    g.run_tty([str(python),'-I','-B',str(code),'--rollback'],env,expected='rollback-held')
    current=g.facts();assert current==before
    assert g.read(STATE/'update.json')['phase']=='rollback-held' and protection(g)==plan
    assert not (STATE/'project-epoch-1/receipt.json').exists() and not (STATE/'project-epoch-1/runtime-commit').exists()
    g.write(R/'project-rollback-before-boot.json',current)
    print('NATIVE_PROJECT_ROLLBACK_OLD_SOURCE_AND_PROFILE_WITHOUT_REBOOT_PASS',flush=True)

def confirm(g,old):
    before=g.read(R/'project-before.json');rolled=g.read(R/'project-rollback-before-boot.json');current=g.facts()
    assert before==rolled and current['bootId']!=before['bootId']
    assert {k:v for k,v in current.items() if k!='bootId'}=={k:v for k,v in before.items() if k!='bootId'}
    plan=protection(g);assert current['selected']==current['boot']==plan['oldClosure'] and g.read(STATE/'update.json')['phase']=='rollback-held'
    p=subprocess.run(['ayusos-stable-update','--check-only'],capture_output=True,text=True,timeout=300)
    assert p.returncode!=0 or p.stdout.strip()=='rollback-held'
    dead=R/'project-rollback-gc-sentinel';dead.write_bytes(b'SYNTHETIC ROLLBACK GC SENTINEL');dead.chmod(0o600)
    path=g.cmd('nix-store','--add',dead,capture_output=True,text=True).stdout.strip()
    assert Path(path).exists();g.cmd('systemctl','start','ayusos-cleanup.service',timeout=300)
    assert Path(path).exists() and g.facts()==current and protection(g)==plan
    assert g.read(STATE/'update.json')['phase']=='rollback-held'
    print('NATIVE_PROJECT_ROLLBACK_REBOOT_OLD_PROFILE_AND_GC_GUARD_PASS',flush=True)

def main():
    g,old=guest();{'prepare':prepare,'confirm':confirm}[sys.argv[1]](g,old)
if __name__=='__main__':main()
