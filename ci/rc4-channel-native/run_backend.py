"""Synthetic installed RC4 native backend transaction proof, not a GUI test or production tool.

Every apply is an explicit test-lab root invocation of the real immutable V2
entry after the authenticated fixture's consent gate. No production trust or
source edits, no forged notifications, no bypass in product. Actual GUI
notification/button/dialog evidence is separately archived; cancel and apply
via graphical consent are not claimed by this backend proof.
"""
import argparse
import json
from pathlib import Path
import re
import shlex
import sys

from host_adapter import installed_adapter

OLD='d3ebd25d3288a03da5664d2b2456e9d2fead889a1f4013c6bceeea33ebc51340'
NEW='f7d88151686dfaa78543a56fdf275d906746f7d4a4d70600fed124447059f433'
JOURNAL='/var/lib/ayusos/rc4-testing-profile-transaction/transaction.json'
PREV='/nix/var/nix/gcroots/ayusos-rc4-testing-previous'
NEXT='/nix/var/nix/gcroots/ayusos-rc4-testing-candidate'
OLD_LINK='/nix/var/nix/profiles/system-'


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--qa-dir',required=True);p.add_argument('--image',required=True);p.add_argument('--image-sha',required=True)
    p.add_argument('--work',required=True);p.add_argument('--tools-iso',required=True);p.add_argument('--tools-sha',required=True)
    p.add_argument('--synthetic-backend-consent',required=True,choices=['AUTHORIZED_DISPOSABLE_RC4_BACKEND_ONLY'])
    a=p.parse_args()
    sys.path.insert(0,a.qa_dir)
    import rc3_vm as qa
    lab=installed_adapter(qa)(a.image,a.image_sha,a.work,a.tools_iso,a.tools_sha,6144)
    state_script='python3 -B /mnt/guest/guest_fixture.py'
    def guest(cmd,timeout=60,marker=None,check=True):
        return lab.run_guest(cmd,timeout=timeout,marker=marker,check=check,mount_tools=False)
    def obj(out,marker):
        m=re.search(re.escape(marker)+r'(\{[^\n]+\})',out)
        if not m:raise RuntimeError('Missing actual '+marker)
        return json.loads(m.group(1))
    def state():return obj(guest(state_script+' state',marker='LAB_STATE='),'LAB_STATE=')
    def same(a,b,watermark=False):
        keys=['profile','booted','bootId','sourceDigest','otherSourceDigest','peripherals','journal']
        if watermark:keys+=['watermark']
        for k in keys:assert a[k]==b[k],(k,a[k],b[k])
    def unprotected():
        guest(' && '.join('test ! -e '+x+' && test ! -L '+x for x in (JOURNAL,PREV,NEXT)))
    def hardware_and_lock():
        out=guest('sha256sum /etc/nixos/hardware-configuration.nix /etc/nixos/flake.lock /etc/nixos/ayusos/config/managed-packages.json')
        rows=dict((name,digest) for digest,name in re.findall(r'(?m)^([a-f0-9]{64})  (/etc/nixos/[^\n]+)$',out))
        assert set(rows)=={'/etc/nixos/hardware-configuration.nix','/etc/nixos/flake.lock','/etc/nixos/ayusos/config/managed-packages.json'}
        return rows
    def queue():
        guest('lpstat -d | grep -F rc4-lab-existing && lpstat -v rc4-lab-existing | grep -F socket://127.0.0.1:9100')
    def boot():lab.start('installed')  # Private nonce-proven serial only; no GUI dependence.
    def shutdown():lab.shutdown_guest(timeout=150)
    def rootwrap():
        out=guest("p=$(nix-store -qR /run/current-system | grep -E '/[^/]+-ayusos-rc4-testing-transaction$'); test -x \"$p/bin/ayusos-rc4-testing-transaction\" && echo LAB_ROOT_WRAPPER=$p/bin/ayusos-rc4-testing-transaction",marker='LAB_ROOT_WRAPPER=')
        m=re.search(r'LAB_ROOT_WRAPPER=(/nix/store/[a-z0-9]+-ayusos-rc4-testing-transaction/bin/ayusos-rc4-testing-transaction)',out)
        if not m:raise RuntimeError('No immutable V2 root entry')
        return shlex.quote(m.group(1))
    def notice():return obj(guest('echo LAB_NOTICE=$(cat /var/lib/ayusos/rc4-testing-notice.json)',marker='LAB_NOTICE='),'LAB_NOTICE=')
    def diag():
        guest('systemctl show ayusos-rc4-testing-check.service -p Result -p ExecMainStatus -p ActiveState --no-pager; journalctl -b -u ayusos-rc4-testing-check.service -u rc4-lab-feed.service --no-pager -n 25 -o cat',timeout=30,check=False)
    def check(expected):
        guest('systemctl start ayusos-rc4-testing-check.service',check=False)
        rc=lab.last_guest_rc;diag();value=notice()
        assert (rc==0)==(expected!='error') and value['status']==expected,(rc,value)
        return value
    def start_feed():
        guest('systemd-run --unit rc4-lab-feed --property=Type=simple '+state_script+' serve')
        guest('for i in $(seq 1 30); do curl --fail --silent https://127.0.0.1:18443/rc4-testing/release.json >/dev/null && exit 0; sleep 1; done; exit 1')
    def apply_rejected(digest,before):
        guest(rootwrap()+' apply '+digest,timeout=120,check=False)
        rc=lab.last_guest_rc;assert rc!=0
        same(before,state(),watermark=True)
    def hold(phase,old,new,digest):
        # Inspect actual on-disk journal, private backup, roots and prior generation.
        code="""import json,os,stat,hashlib
from pathlib import Path
r=Path('/var/lib/ayusos/rc4-testing-profile-transaction');p=r/'transaction.json';d=json.loads(p.read_bytes())
for f in (p,r/'manifest.json',r/'manifest.sig',r/'public.pem',r/'peripherals.original.nix',r/'peripherals.target.nix'):
 st=f.lstat();assert stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o077
assert hashlib.sha256((r/'manifest.json').read_bytes()).hexdigest()==d['manifestSha256']
assert hashlib.sha256((r/'peripherals.original.nix').read_bytes()).hexdigest()=='"""+OLD+"""'
assert hashlib.sha256((r/'peripherals.target.nix').read_bytes()).hexdigest()=='"""+NEW+"""'
for name,key in [('ayusos-rc4-testing-previous','old'),('ayusos-rc4-testing-candidate','new')]:
 root=Path('/nix/var/nix/gcroots')/name;assert root.is_symlink() and root.lstat().st_uid==0 and str(root.resolve(strict=True))==d[key]
prior=Path('/nix/var/nix/profiles')/('system-'+d['generation']+'-link');assert prior.is_symlink() and prior.lstat().st_uid==0 and str(prior.resolve(strict=True))==d['old']
print('LAB_HOLD='+json.dumps(d,sort_keys=True,separators=(',',':')))
"""
        d=obj(guest('python3 -B -c '+shlex.quote(code),marker='LAB_HOLD='),'LAB_HOLD=')
        assert d['phase']==phase and d['old']==old and d['new']==new and d['manifestSha256']==digest,d
        return d
    def cleanup_guard(phase,old,new,digest):
        # The lab disables the timer, not the service. Start real cleanup only
        # after proving the actual negative condition and durable journal.
        hold(phase,old,new,digest)
        guest("systemctl cat ayusos-cleanup.service | grep -Fx 'ConditionPathExists=!/var/lib/ayusos/rc4-testing-profile-transaction/transaction.json' && test -f "+JOURNAL)
        guest("systemctl start ayusos-cleanup.service && systemctl show ayusos-cleanup.service -p ConditionResult -p Result --no-pager | tee /run/rc4-lab-cleanup-result && grep -Fx 'ConditionResult=no' /run/rc4-lab-cleanup-result")
        hold(phase,old,new,digest)
        print('NATIVE_CLEANUP_CONDITION_SKIPPED_PROTECTED_HOLD',phase,flush=True)
    try:
        boot();initial=state();assert initial['profile']==initial['booted'] and initial['peripherals']==OLD
        unprotected()
        guest("lpinfo -m | grep -F drv:///sample.drv/deskjet.ppd && lpadmin -p rc4-lab-existing -E -v socket://127.0.0.1:9100 -m drv:///sample.drv/deskjet.ppd -o printer-is-shared=false && lpadmin -d rc4-lab-existing")
        queue()
        guest(state_script+' bootstrap-stage',timeout=2700,marker='LAB_BOOTSTRAP_BUILT_NO_MUTATION')
        same(initial,state(),watermark=True)
        guest(state_script+' bootstrap-commit SYNTHETIC_LAB_OPT_IN',timeout=2700,marker='LAB_BOOTSTRAP_NEXT_BOOT_PREPARED_NO_RESTART')
        pre_boot=state();assert pre_boot['booted']==initial['booted'] and pre_boot['bootId']==initial['bootId'] and pre_boot['profile']!=initial['profile']
        shutdown();boot();baseline=state()
        assert baseline['profile']==baseline['booted']==pre_boot['profile'] and baseline['peripherals']==OLD
        config_hashes=hardware_and_lock();queue();unprotected()
        guest(state_script+' feed 1 corrupt',marker='LAB_FEED_SEQUENCE');start_feed()
        guest(state_script+' preflight 1 invalid',marker='LAB_NATIVE_INVALID_SIGNATURE_REJECT_PASS')
        check('error');same(baseline,state(),watermark=True);unprotected()
        guest(state_script+' feed 5 pending',marker='LAB_FEED_SEQUENCE')
        guest(state_script+' preflight 5',marker='LAB_NATIVE_SIGNED_PENDING_READONLY_PASS')
        pending=check('pending');assert pending['sequence']==5
        seen5=state();assert seen5['watermark']['sequence']==5;same(baseline,seen5);unprotected()
        apply_rejected(pending['sha256'],seen5);unprotected()
        guest(state_script+' feed 4',marker='LAB_FEED_SEQUENCE');check('error');same(seen5,state(),watermark=True);unprotected()
        guest(state_script+' feed 6',marker='LAB_FEED_SEQUENCE');preview=check('available');digest=preview['sha256']
        assert preview['sequence']==6 and re.fullmatch('[0-9a-f]{64}',digest) and preview['action']=='repair-printing'
        seen6=state();same(baseline,seen6);assert seen6['watermark']['sequence']==6 and seen6['watermark']['sha256']==digest
        unprotected();apply_rejected('0'*64,seen6);unprotected()
        print('NATIVE_BACKEND_NOT_AUTO_APPLIED_AND_NEGATIVE_GATES_PASS',flush=True)
        # Here - and only in this synthetic disposable authorized backend lab -
        # explicitly call the same immutable root entry normally reached after
        # GUI confirmation+pkexec. No substitute for graphical consent claims.
        assert a.synthetic_backend_consent=='AUTHORIZED_DISPOSABLE_RC4_BACKEND_ONLY'
        print('SYNTHETIC_LAB_EXPLICIT_ROOT_CONSENT_EXACT_SIGNED_DIGEST',digest,flush=True)
        out=guest('umask 077; rc=0; '+rootwrap()+' apply '+digest+' >/run/rc4-lab-apply.stdout 2>/run/rc4-lab-apply.stderr || rc=$?; cat /run/rc4-lab-apply.stderr; echo LAB_APPLY_STATUS=$rc; echo LAB_APPLY_STDOUT_BEGIN; cat /run/rc4-lab-apply.stdout; echo LAB_APPLY_STDOUT_END; exit "$rc"',timeout=2700,marker='LAB_APPLY_STATUS=0')
        m=re.search(r'LAB_APPLY_STDOUT_BEGIN\n(.*?)\nLAB_APPLY_STDOUT_END',out,re.S)
        if not m:raise RuntimeError('Missing actual apply stdout protocol')
        actual_stdout=m.group(1).strip()
        assert actual_stdout.splitlines()[-1]=='prepared-for-voluntary-boot',repr(actual_stdout)
        protocol_ok=actual_stdout=='prepared-for-voluntary-boot'
        print('NATIVE_GUI_SUCCESS_STDOUT_PROTOCOL_'+('MATCH' if protocol_ok else 'MISMATCH'),flush=True)
        prepared=state();old=baseline['profile'];new=prepared['profile']
        assert prepared['bootId']==baseline['bootId'] and prepared['booted']==baseline['booted']==old and new!=old
        assert prepared['peripherals']==NEW and prepared['otherSourceDigest']==baseline['otherSourceDigest'] and prepared['journal']
        assert hardware_and_lock()==config_hashes;queue()
        record=hold('committed',old,new,digest);assert record['bootId']==baseline['bootId']
        cleanup_guard('committed',old,new,digest)
        print('NATIVE_BACKEND_PREPARED_NO_AUTO_REBOOT_PASS',flush=True)
        shutdown();boot();applied=state()
        assert applied['profile']==applied['booted']==new and applied['bootId']!=baseline['bootId']
        assert applied['peripherals']==NEW and applied['otherSourceDigest']==baseline['otherSourceDigest']
        assert hardware_and_lock()==config_hashes
        guest('systemctl is-active --quiet avahi-daemon.service');queue();hold('committed',old,new,digest);start_feed()
        apply_rejected(digest,applied);hold('committed',old,new,digest)
        guest(rootwrap()+' restore-source '+digest,check=False);assert lab.last_guest_rc!=0
        same(applied,state(),watermark=True);hold('committed',old,new,digest)
        print('NATIVE_BACKEND_NEW_GENERATION_BOOT_AND_REPLAY_REJECT_PASS',flush=True)
        # Deliberately select exact previous profile for next boot, not switch.
        guest('g='+shlex.quote(record['generation'])+'; test "$(readlink -f '+OLD_LINK+'"$g"-link)" = '+shlex.quote(old)+' && nix-env --profile /nix/var/nix/profiles/system --switch-generation "$g" && '+shlex.quote(old+'/bin/switch-to-configuration')+' boot')
        old_selected=state();assert old_selected['profile']==old and old_selected['booted']==new and old_selected['bootId']==applied['bootId']
        shutdown();boot();old_boot=state();assert old_boot['profile']==old_boot['booted']==old and old_boot['bootId']!=applied['bootId']
        assert old_boot['peripherals']==NEW;hold('committed',old,new,digest);queue();start_feed()
        # Wrong restoration consent digest is cancelled, not a successful write.
        guest(rootwrap()+' restore-source '+('0'*64),marker='cancelled')
        same(old_boot,state(),watermark=True);hold('committed',old,new,digest)
        guest(rootwrap()+' restore-source '+digest,marker='source-restored')
        final=state();assert final['profile']==final['booted']==old and final['bootId']==old_boot['bootId']
        assert final['peripherals']==OLD and final['sourceDigest']==baseline['sourceDigest'] and final['otherSourceDigest']==baseline['otherSourceDigest']
        assert hardware_and_lock()==config_hashes;queue();hold('restored',old,new,digest)
        cleanup_guard('restored',old,new,digest)
        restored_notice=check('rollback-held');assert restored_notice['sha256']==digest
        before_replay=state();apply_rejected(digest,before_replay);hold('restored',old,new,digest)
        shutdown();lab.verify_secondary('backend-final')
        print('NATIVE_RC4_BACKEND_EXPLICIT_ROOT_APPLY_BOOT_ROLLBACK_AND_CLEANUP_GUARD_PASS',flush=True)
        assert protocol_ok, 'Backend proven but exact GUI success stdout protocol mismatched'
    except BaseException:
        if lab.proc is not None and lab.control is not None:
            try:
                diag();guest('systemctl show ayusos-cleanup.service -p ConditionResult -p Result --no-pager; test ! -f '+JOURNAL+' || cat '+JOURNAL,check=False)
            except Exception as diagnostic:print('LAB_BACKEND_DIAGNOSTIC_UNAVAILABLE',type(diagnostic).__name__,flush=True)
        raise
    finally:
        if lab.proc is not None:lab.stop(force=True)


if __name__=='__main__':main()
