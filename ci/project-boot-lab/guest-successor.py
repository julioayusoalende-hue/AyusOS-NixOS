"""Disposable installed VM only, actual new epoch runtime; never production."""
import contextlib
import hashlib
import importlib.util
import json
from pathlib import Path
import ssl
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

GUEST=Path(__file__).resolve().parent
R=Path('/var/lib/ayusos/stable-native-lab')
STATE=Path('/var/lib/ayusos');SOURCE=Path('/etc/nixos/ayusos')
DEPOSIT=STATE/'project-epoch-1';PROFILE=Path('/nix/var/nix/profiles/system');BOOT=Path('/run/booted-system')
SUFFIX='-stable-987.0-STABLE-epoch-1'

def sha(raw):return hashlib.sha256(raw).hexdigest()
def raw(p):return Path(p).read_bytes()
def read(p):return json.loads(raw(p))
def load_old():
    s=importlib.util.spec_from_file_location('signed_lab',GUEST/'signed-lab.py');old=importlib.util.module_from_spec(s);s.loader.exec_module(old);old.guard();assert old.installed_id()==old.LAB;return old

def facts(old):
    result=old.facts();result['user']=sha(raw('/home/rc3test/.config/ayusos-project-test.txt'))
    result['marker']=sha(raw(STATE/'stable-protected.json'));result['receipt']=sha(raw(DEPOSIT/'receipt.json'))
    result['rootCommit']=sha(raw(DEPOSIT/'runtime-commit'));return result

def execute(*args,expected,timeout=4200):
    p=subprocess.run(['ayusos-stable-update',*args],check=True,capture_output=True,text=True,timeout=timeout)
    print(p.stderr[-4000:],flush=True);assert p.stdout.strip()==expected,(args,p.stdout[-1000:]);return p

@contextlib.contextmanager
def server(index,sig):
    data={'/stable/epochs/1/index.json':index,'/stable/epochs/1/index.sig':sig}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            value=data.get(self.path)
            if value is None:self.send_error(404);return
            self.send_response(200);self.send_header('Content-Length',str(len(value)));self.end_headers();self.wfile.write(value)
        def log_message(self,*_):pass
    with ThreadingHTTPServer(('127.0.0.1',18443),Handler) as srv:
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(R/'tls-public.pem',R/'tls-private.pem');srv.socket=tls.wrap_socket(srv.socket,server_side=True)
        th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
        try:yield
        finally:srv.shutdown();th.join(5);assert not th.is_alive()

def preserved(before,after):
    for key in ('hardware','config','profileConfig','lock','user','marker','receipt','rootCommit'):
        assert before[key]==after[key],key

def prepare(old):
    P,I,F,U=old.product();import routine_fixture as RF
    before=facts(old);assert before['booted']==before['profile'] and before['sourceSha256']==before['bootedCatalogueSha256'];assert not (STATE/'update.json').exists()
    assert not (STATE/('stable-protected'+SUFFIX+'.json')).exists()
    cat=F.catalogue(Path('/etc/nixos'),BOOT.resolve(strict=True),0)
    genesis=raw(DEPOSIT/'new-index.json');genesis_sig=raw(DEPOSIT/'new-index.sig')
    idx,sig,digest,proof=RF.build(SOURCE,cat,genesis,genesis_sig,R/'sign.pem')
    old.write(R/'successor-index.json',idx);old.write(R/'successor-index.sig',sig);old.write(R/'successor-evidence.json',old.canon(dict(before=before,proof=proof,digest=digest)))
    with server(idx,sig):
        execute('--check-only',expected='available',timeout=300);assert facts(old)==before
        notice=read(STATE/('update-notice'+SUFFIX+'.json'));assert notice['manifestSha256']==digest and notice['manualAllowed'] is True
        execute('--apply',digest,expected='prepared-for-boot')
    after=facts(old);preserved(before,after)
    assert after['booted']==before['booted'] and after['bootId']==before['bootId'] and after['profile']!=before['profile']
    assert after['sourceSha256']==proof['after']['sourceSha256'] and after['selectedCatalogueSha256']==proof['after']['sourceSha256']
    assert (STATE/('stable-protected'+SUFFIX+'.json')).is_file() and sha(raw(SOURCE/RF.PATH))==proof['after_file']
    # The actual installed service must refuse GC while the successor is
    # prepared, even with no GUI session or operator present.
    dead=R/'pending-epoch-gc-sentinel';old.write(dead,b'SYNTHETIC PENDING EPOCH GC SENTINEL')
    dead_store=old.run('nix-store','--add',dead,capture_output=True,text=True).stdout.strip()
    assert Path(dead_store).exists()
    execstart=subprocess.check_output(['systemctl','show','-p','ExecStart','--value','ayusos-cleanup.service'],text=True)
    assert 'ayusos-stable-update --cleanup' in execstart,execstart
    subprocess.run(['systemctl','start','ayusos-cleanup.service'],check=True,timeout=300)
    assert Path(dead_store).exists() and facts(old)==after
    print('NATIVE_INSTALLED_CLEANUP_SERVICE_HOLDS_PENDING_SUCCESSOR_PASS',flush=True)
    old.write(R/'successor-prepared.json',old.canon(after))
    print('NATIVE_FIRST_EPOCH_SUCCESSOR_PREPARED_NO_REBOOT_PASS',flush=True)

def confirm(old):
    P,I,F,U=old.product()
    e=read(R/'successor-evidence.json');before=e['before'];proof=e['proof'];prepared=read(R/'successor-prepared.json');current=facts(old)
    preserved(before,current);assert current['booted']==current['profile']==prepared['profile'] and current['bootId']!=before['bootId']
    assert current['sourceSha256']==current['bootedCatalogueSha256']==proof['after']['sourceSha256']
    execute('--confirm-booted',expected='applied',timeout=600)
    assert raw(STATE/('update-sequence'+SUFFIX))==str(proof['sequence']).encode()
    assert not (STATE/('stable-protected'+SUFFIX+'.json')).exists() and not (STATE/'update.json').exists()
    with server(raw(R/'successor-index.json'),raw(R/'successor-index.sig')):execute('--check-only',expected='current',timeout=300)
    committed=facts(old);assert committed==current
    with server(raw(DEPOSIT/'new-index.json'),raw(DEPOSIT/'new-index.sig')):
        p=subprocess.run(['ayusos-stable-update','--check-only'],capture_output=True,text=True,timeout=300)
        assert p.returncode!=0 and facts(old)==committed
        assert 'anterior' in p.stderr.lower() or 'retrocedido' in p.stderr.lower(),p.stderr[-1200:]
    with server(raw(R/'successor-index.json'),raw(R/'successor-index.sig')):execute('--check-only',expected='current',timeout=300)
    assert facts(old)==committed
    print('NATIVE_FIRST_EPOCH_SUCCESSOR_CONFIRMED_AND_REPLAY_REJECTED_PASS',flush=True)

def cleanup(old):
    # Only isolated runner, actual root-owned Nix profile, synthetic signed
    # receipt. Execute the immutable installed systemd service.
    P,I,F,U=old.product();import stable_update as S
    before=facts(old);receipt=read(DEPOSIT/'receipt.json')
    tx=S.StableTransaction(Path('/etc/nixos'),STATE,PROFILE,BOOT,Path('/proc/sys/kernel/random/boot_id'),P.identity(raw('/etc/ayusos/release-identity.json')))
    key=Path('/etc/ayusos/stable-update-public.pem');cfg=raw('/etc/ayusos/stable-channel.json')
    dead=R/'post-epoch-gc-sentinel';old.write(dead,b'SYNTHETIC POST-EPOCH UNROOTED GC SENTINEL');dead_store=old.run('nix-store','--add',dead,capture_output=True,text=True).stdout.strip()
    assert Path(dead_store).exists()
    execstart=subprocess.check_output(['systemctl','show','-p','ExecStart','--value','ayusos-cleanup.service'],text=True)
    assert 'ayusos-stable-update --cleanup' in execstart,execstart
    timer=subprocess.check_output(['systemctl','show','-p','Persistent','--value','ayusos-cleanup.timer'],text=True).strip()
    assert timer=='yes',timer
    subprocess.run(['systemctl','start','ayusos-cleanup.service'],check=True,timeout=2400)
    assert not Path(dead_store).exists()
    print('NATIVE_INSTALLED_PERSISTENT_CLEANUP_SERVICE_PASS',flush=True)
    assert facts(old)==before
    for end,closure,gen in [('previous',receipt['oldClosure'],receipt['priorGeneration']),('candidate',receipt['newClosure'],receipt['confirmedGeneration'])]:
        assert Path(closure).exists() and (tx.gcroots/('ayusos-project-epoch-1-'+end)).resolve(strict=True)==Path(closure)
        assert (PROFILE.parent/('system-'+gen+'-link')).resolve(strict=True)==Path(closure)
    print('NATIVE_POST_SUCCESSOR_GC_PRESERVES_PROJECT_ROOTS_AND_PROFILE_PASS',flush=True)

def main():
    old=load_old();actions={'prepare':prepare,'confirm':confirm,'cleanup':cleanup};actions[sys.argv[1]](old)
if __name__=='__main__':main()
