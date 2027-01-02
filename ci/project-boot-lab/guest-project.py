"""Hosted disposable installed guest only. Distinct test key / identity / URL."""
import importlib.util
import json
import os
import pty
import selectors
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import hashlib

GUEST=Path(__file__).resolve().parent
R=Path('/var/lib/ayusos/stable-native-lab')
STATE=Path('/var/lib/ayusos');SOURCE=Path('/etc/nixos/ayusos')
PROFILE=Path('/nix/var/nix/profiles/system');BOOT=Path('/run/booted-system')
CANDIDATE='be796131a70c7878f5055ee217e1d9c1fc896190'
LAB_ID='987.0-STABLE'

def sha(raw):return hashlib.sha256(raw).hexdigest()
def raw(p):return Path(p).read_bytes()
def read(p):return json.loads(raw(p))
def write(p,obj):
    p=Path(p);p.write_text(json.dumps(obj,sort_keys=True));p.chmod(0o600)
def cmd(*args,**kw):return subprocess.run(list(map(str,args)),check=True,**kw)
def load_old():
    spec=importlib.util.spec_from_file_location('signed_lab',GUEST/'signed-lab.py');old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old);old.guard();return old

def facts():
    return dict(boot=str(BOOT.resolve(strict=True)),selected=str(PROFILE.resolve(strict=True)),
       bootId=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
       outer={n:sha(raw(Path('/etc/nixos')/n)) for n in ('configuration.nix','hardware-configuration.nix','ayusos-profile.nix','flake.lock')},
       source=sha(raw(SOURCE/'config/stable-source-paths.json')),
       user=sha(raw('/home/rc3test/.config/ayusos-project-test.txt')))

def run_tty(argv,env,*,expected,timeout=4200):
    """Explicit SYNTHETIC VM consent only, never on a user's real device."""
    pid,fd=pty.fork()
    if pid==0:os.execve(argv[0],argv,env)
    sel=selectors.DefaultSelector();sel.register(fd,selectors.EVENT_READ)
    out=bytearray();sent=False;end=time.monotonic()+timeout
    try:
        while time.monotonic()<end:
            if not sel.select(1):
                done,status=os.waitpid(pid,os.WNOHANG)
                if done:break
                continue
            try:data=os.read(fd,65536)
            except OSError:data=b''
            if not data:done,status=os.waitpid(pid,0);break
            out.extend(data);sys.stdout.buffer.write(data);sys.stdout.buffer.flush()
            if len(out)>16*1024*1024:raise RuntimeError('bounded output exceeded')
            if not sent and 'Escribe SI para continuar:'.encode() in out:
                os.write(fd,b'SI\n');sent=True
        else:raise TimeoutError('VM project operator timeout')
        if not sent or not os.WIFEXITED(status) or os.WEXITSTATUS(status)!=0 or expected.encode() not in out:
            raise RuntimeError('expected native TTY completion missing')
    finally:sel.close();os.close(fd)

def prepare(old):
    assert old.installed_id()==LAB_ID and not (STATE/'project-epoch-1').exists()
    before=facts();assert before['boot']==before['selected']
    write(R/'project-before.json',before)
    candidate_tar=GUEST/'candidate.tar'
    expected=(GUEST/'candidate.sha256').read_text().strip()
    assert sha(raw(candidate_tar))==expected
    # Materialize exact reviewed candidate, then normalize with the frozen
    # installer. No externally supplied executable runs before test protocol.
    raw_dir=R/'candidate-raw';raw_dir.mkdir(mode=0o700)
    # Git archive emits group-writable modes by default. Extract into this
    # private disposable root with root ownership and a restrictive umask;
    # the production installer must continue rejecting writable payloads.
    cmd('tar','--no-same-owner','--no-same-permissions','-xf',candidate_tar,'-C',raw_dir,umask=0o022)
    import stat
    for entry in raw_dir.rglob('*'):
        info=entry.lstat()
        assert info.st_uid==0 and (stat.S_ISLNK(info.st_mode) or not info.st_mode&0o022), entry.relative_to(raw_dir)
    sys.path.insert(0,str(SOURCE/'installer'))
    import target as installer
    target=R/'candidate-normalized';installer.copy_managed_payload(raw_dir,target)
    sys.path.insert(0,str(GUEST))
    import lab_source as L
    pem=raw(R/'public.pem');assert sha(pem)!=L.PIN
    changes=L.adapt(target,pem,candidate=True);assert len(changes)==10
    write(R/'fixture-adaptation.json',changes)
    sys.path.insert(0,str(target/'scripts'))
    import build_lab_bundle as G,build_launcher as B,trusted_tools as T
    # LAB modules are the candidate exact bytes with only enumerated trust
    # substitutions. No production key, no publication evidence claims.
    artifacts=G.bundle(SOURCE,target,R/'sign.pem',commit=CANDIDATE)
    B.PIN=sha(pem)
    modules={name:raw(GUEST/name if name=='prepare_main.py' else target/'scripts'/name) for name in B.MODULES}
    launcher=R/'project-launcher.py';launcher.write_bytes(B.build(modules,artifacts));launcher.chmod(0o600)
    sig=R/'project-launcher.sig';sig.write_bytes(cmd('openssl','dgst','-sha256','-sign',R/'sign.pem',launcher,capture_output=True).stdout);sig.chmod(0o600)
    # Use real frozen immutable runtime and verified-copy gate before execution.
    python,paths,tools=T.runtime(BOOT.resolve(strict=True))
    protected=R/'project-authenticated';protected.mkdir(mode=0o700)
    code=T.authenticate_copy(launcher,sig,pem,tools['openssl'],protected,expected_pin=sha(pem))
    env={'PATH':paths+':'+str(BOOT.resolve()/'sw/bin'),'HOME':'/root','LANG':'C.UTF-8','TERM':'linux'}
    # Diagnostic only on the already-guarded synthetic, disposable VM.
    # Run exact reviewed projection with exactly the authenticated launcher's
    # environment, on both old and newly verified candidate configuration.
    # Do not let production evaluations disclose stderr on real installations.
    import effective_proof as E,stage_source as S,shutil
    import project_migration as PM
    diag_stage=None
    def diag_eval(path,label,selected_env):
        def traced(args,**kw):
            try:
                return subprocess.run(args,env=selected_env,**kw)
            except subprocess.CalledProcessError as e:
                report=(e.stderr or b'') if isinstance(e.stderr,bytes) else str(e.stderr or '').encode()
                print('NATIVE_PROJECT_DIAGNOSTIC',label,'exit',e.returncode,report[-6000:].decode(errors='replace'),flush=True)
                raise
            except OSError as e:
                print('NATIVE_PROJECT_DIAGNOSTIC',label,type(e).__name__,e.errno,flush=True)
                raise
        return E.evaluate(path,run=traced)
    try:
        # G.bundle() has already verified the full signed public bridge
        # and both inventories with the synthetic pinned key.
        diag_stage,diag_proof=S.create_stage(SOURCE.parent,SOURCE.parent.parent,artifacts['archive.zip'],
                                      {'manifest':PM.load(artifacts['migration.json'])},owner=0)
        failures=[]
        for label,tree in [('old',SOURCE.parent),('candidate',diag_stage)]:
            try:diag_eval(tree,label+'-launcher-env',env)
            except ValueError:
                failures.append(label)
                # Same synthetic tree, compare the ordinary guest shell
                # environment for diagnosis. Not a bypass or product run.
                try:
                    diag_eval(tree,label+'-guest-env',dict(os.environ))
                    print('NATIVE_PROJECT_DIAGNOSTIC_INHERITED_ENV_PASS',label,
                          ','.join(k for k in ('NIX_SSL_CERT_FILE','SSL_CERT_FILE','NIX_REMOTE','NIX_CONFIG','NIX_PATH','XDG_RUNTIME_DIR','USER','LOGNAME') if k in os.environ),flush=True)
                except ValueError:
                    print('NATIVE_PROJECT_DIAGNOSTIC_BOTH_ENV_REFUSED',label,flush=True)
        if failures:raise ValueError('synthetic native projection diagnostic refused: '+','.join(failures))
        print('NATIVE_PROJECT_DIAGNOSTIC_BOTH_EXACT_PROJECTIONS_PASS',flush=True)
        S.verify_stage(SOURCE.parent,diag_stage,diag_proof,owner=0,phase='before')
    finally:
        if diag_stage is not None:shutil.rmtree(diag_stage.parent)
    run_tty([str(python),'-I','-B',str(code),'--prepare'],env,expected='await-voluntary-boot')
    after=facts();assert after['boot']==before['boot'] and after['bootId']==before['bootId'] and after['selected']!=before['selected']
    assert after['outer']==before['outer'] and after['user']==before['user']
    plan=read(STATE/'project-epoch-1/plan.json');assert after['selected']==plan['newClosure']
    assert (STATE/'stable-protected.json').is_file() and read(STATE/'update.json')['phase']=='await-voluntary-boot'
    assert (SOURCE/'packages/hplip.nix').is_file()
    assert sha(raw(SOURCE/'packages/hplip-ipp-discovery.patch'))=='bdac95683e87eac9caa882cba69cf47afae11d02197e1b11c9b4376f978ebf6d'
    # Actual legacy maintenance must refuse the code-class marker and retain
    # an unrooted store item while the explicit project transaction is pending.
    dead=R/'gc-sentinel';dead.write_bytes(b'LAB GC SENTINEL');store=cmd('nix-store','--add',dead,capture_output=True,text=True).stdout.strip()
    legacy=subprocess.run(['ayusos-stable-update','--check-only'],capture_output=True,text=True)
    assert legacy.returncode!=0 or legacy.stdout.strip()=='rollback-held'
    assert facts()==after and read(STATE/'update.json')['phase']=='await-voluntary-boot'
    cmd('systemctl','start','ayusos-cleanup.service');assert Path(store).exists()
    write(R/'project-prepared.json',after)
    print('NATIVE_PROJECT_PREPARED_NO_REBOOT_PASS',flush=True)

def confirm(old):
    assert old.installed_id()==LAB_ID
    initial=read(R/'project-before.json');prepared=read(R/'project-prepared.json');current=facts()
    assert current['boot']==current['selected']==prepared['selected'] and current['bootId']!=initial['bootId']
    assert current['outer']==initial['outer'] and current['user']==initial['user']
    # A mere boot cannot invent affirmative consent.
    assert subprocess.run(['ayusos-project-transition','--continue-confirmation']).returncode!=0
    assert read(STATE/'update.json')['phase']=='await-voluntary-boot'
    operator=str(Path('/run/current-system/sw/bin/ayusos-project-transition').resolve(strict=True))
    env={'PATH':'/run/current-system/sw/bin:/run/wrappers/bin','HOME':'/root','LANG':'C.UTF-8','TERM':'linux'}
    run_tty([operator,'--confirm'],env,expected='committed-runtime-pending')
    assert read(STATE/'update.json')['phase']=='committed'
    cmd('ayusos-stable-update','--recover',timeout=300)
    assert not (STATE/'update.json').exists() and (STATE/'project-epoch-1/runtime-commit').is_file()
    assert (STATE/'stable-protected.json').is_file()
    assert (STATE/'project-epoch-1/runtime-head').is_file()
    assert facts()==current
    print('NATIVE_ACTUAL_PROJECT_BOOT_CONFIRM_HANDOFF_PASS',flush=True)

def main():
    old=load_old();phase=sys.argv[1]
    if phase=='prepare':prepare(old)
    elif phase=='confirm':confirm(old)
    else:raise ValueError('unknown phase')
if __name__=='__main__':main()
