"""Native bootstrap-only proof. Synthetic outer signing, actual one-time CLI consent.
No production feed/keys, no graphical/update/printing test repetition.
"""
import argparse,json,re,shlex,sys
from host_adapter import installed_adapter
OLD='d3ebd25d3288a03da5664d2b2456e9d2fead889a1f4013c6bceeea33ebc51340'
LOCK='863aff7090f81e9739a71a6970c0cb76b401d4adfa42323f0f92df5541248d1c'
CATALOG='37517e5f3dc66819f61f5a7bb8ace1921282415f10551d2defa5c3eb0985b570'
CUSTOM='RC4 disposable custom settings preserved'

def main():
    p=argparse.ArgumentParser();p.add_argument('--qa-dir',required=True);p.add_argument('--image',required=True);p.add_argument('--image-sha',required=True);p.add_argument('--work',required=True);p.add_argument('--tools-iso',required=True);p.add_argument('--tools-sha',required=True)
    p.add_argument('--synthetic-bootstrap-consent',required=True,choices=['AUTHORIZED_DISPOSABLE_BOOTSTRAP_ONLY']);a=p.parse_args();sys.path.insert(0,a.qa_dir);import rc3_vm as qa
    lab=installed_adapter(qa)(a.image,a.image_sha,a.work,a.tools_iso,a.tools_sha,6144);entry='python3 -B /mnt/guest/bootstrap_fixture.py'
    def guest(command,timeout=60,marker=None,check=True):return lab.run_guest(command,timeout=timeout,marker=marker,check=check,mount_tools=False)
    def state():
        out=guest(entry+' state',marker='LAB_BOOTSTRAP_STATE=');m=re.search(r'LAB_BOOTSTRAP_STATE=(\{[^\n]+\})',out)
        if not m:raise RuntimeError('No real installed bootstrap state')
        return json.loads(m.group(1))
    def equal(a,b):assert a==b,(a,b)
    def unchanged(a,b):
        for k in ('unaffectedSha256','peripherals','hardware','catalog','lock'):assert a[k]==b[k],(k,a[k],b[k])
    def custom_queue():guest('test "$(cat /etc/rc4-lab-custom-marker)" = '+shlex.quote(CUSTOM)+' && lpstat -d | grep -F rc4-lab-existing && lpstat -v rc4-lab-existing | grep -F socket://127.0.0.1:9100')
    def roots(s,old,new,phase):
        assert s['journal'] and s['record']['phase']==phase and s['record']['old']==old and s['record']['new']==new
        assert s['bootstrapRoots']==[old,new],s['bootstrapRoots']
        prior='/nix/var/nix/profiles/system-'+s['record']['generation']+'-link';guest('test -L '+shlex.quote(prior)+' && test "$(readlink -f '+shlex.quote(prior)+')" = '+shlex.quote(old))
    def invoke(action,answer,marker=None,timeout=2700):return guest(entry+' invoke '+action+' '+answer,timeout=timeout,marker=marker)
    def boot(online=False):lab.start('installed',online=online)
    def shutdown():lab.shutdown_guest(timeout=150)
    def old_cleanup_hold():
        path='/run/systemd/system/ayusos-cleanup.service.d/99-ayusos-rc4-bootstrap-hold.conf'
        guest(f"test -f {path} && test ! -L {path} && test \"$(stat -c '%u:%a' {path})\" = 0:644 && grep -Fx 'ConditionPathExists=!/var/lib/ayusos/rc4-testing-bootstrap/transaction.json' {path}")
        guest("systemctl show ayusos-cleanup.service -p LoadState -p DropInPaths -p Conditions --no-pager | tee /run/rc4-bootstrap-hold-properties && grep -Fx 'LoadState=loaded' /run/rc4-bootstrap-hold-properties && grep -F '"+path+"' /run/rc4-bootstrap-hold-properties && grep -F '/var/lib/ayusos/rc4-testing-bootstrap/transaction.json' /run/rc4-bootstrap-hold-properties")
        guest("systemctl start ayusos-cleanup.service && systemctl show ayusos-cleanup.service -p ConditionResult --no-pager | grep -Fx 'ConditionResult=no'")
        print('NATIVE_BOOTSTRAP_ORIGINAL_RUNTIME_DROPIN_EFFECTIVE_SKIP_PASS',flush=True)
    def gc_sentinel():
        # Synthetic unrooted store file, never touch host or real user files.
        out=guest("printf 'disposable RC4 bootstrap GC guard sentinel\n' > /run/rc4-bootstrap-gc-sentinel; p=$(nix-store --add /run/rc4-bootstrap-gc-sentinel); test -f \"$p\" && nix-store --gc --print-dead | grep -Fx \"$p\" && echo LAB_GC_SENTINEL=$p",timeout=90,marker='LAB_GC_SENTINEL=')
        m=re.search(r'LAB_GC_SENTINEL=(/nix/store/[a-z0-9]+-rc4-bootstrap-gc-sentinel)',out)
        if not m:raise RuntimeError('No verified disposable unrooted GC sentinel')
        return m.group(1)
    def new_cleanup_hold():
        guest(entry+' cleanup-script-guard',marker='NATIVE_BOOTSTRAP_ACTUAL_DUAL_CLEANUP_SCRIPT_GUARD_PASS committed')
        sentinel=gc_sentinel()
        guest('systemctl start ayusos-cleanup.service && test -f '+shlex.quote(sentinel)+" && systemctl show ayusos-cleanup.service -p Result -p ExecMainStatus --no-pager")
        print('NATIVE_BOOTSTRAP_COMMITTED_CLEANUP_SKIPPED_GC_SENTINEL_RETAINED',flush=True)
        return sentinel
    def printer_cleanup_hold(sentinel):
        guest(entry+' cleanup-script-guard',marker='NATIVE_BOOTSTRAP_ACTUAL_DUAL_CLEANUP_SCRIPT_GUARD_PASS confirmed')
        path='/var/lib/ayusos/rc4-testing-profile-transaction';marker=path+'/transaction.json'
        # Synthetic malformed journal exercises existence guard only, never
        # pass it to updater or perform a printer repair. Offline fixture.
        guest(f"test ! -e {path} && test ! -L {path} && (flock -w 30 9 && umask 077 && mkdir {path} && printf 'SYNTHETIC_GUARD_ONLY\\n' > {marker}) 9>/var/lib/ayusos/maintenance.lock")
        guest('systemctl start ayusos-cleanup.service && test -f '+shlex.quote(sentinel)+" && test \"$(cat "+marker+")\" = SYNTHETIC_GUARD_ONLY")
        guest(f"(flock -w 30 9 && test \"$(cat {marker})\" = SYNTHETIC_GUARD_ONLY && rm -- {marker} && rmdir -- {path}) 9>/var/lib/ayusos/maintenance.lock")
        print('NATIVE_BOOTSTRAP_PRINTER_JOURNAL_CLEANUP_SKIP_PASS',flush=True)
    try:
        boot(online=True)  # Build cache only; original RC4 contains no enabled trust channel.
        initial=state();old=initial['selected']
        assert initial['booted']==old and initial['peripherals']==OLD and initial['lock']==LOCK and initial['catalog']==CATALOG
        assert not initial['modulePresent'] and not initial['journal'] and initial['bootstrapRoots']==[None,None] and initial['runtimeHold'] is None
        guest("lpinfo -m | grep -F drv:///sample.drv/deskjet.ppd && lpadmin -p rc4-lab-existing -E -v socket://127.0.0.1:9100 -m drv:///sample.drv/deskjet.ppd -o printer-is-shared=false && lpadmin -d rc4-lab-existing");custom_queue()
        guest(entry+' verify-outer',marker='NATIVE_BOOTSTRAP_LOADER_PIN_SIGNATURE_EXACT_INNER_PASS');equal(initial,state())
        invoke('prepare','NO',marker='cancelled',timeout=30);equal(initial,state());custom_queue()
        print('NATIVE_BOOTSTRAP_EXPLICIT_DECLINE_NO_MUTATION_PASS',flush=True)
        assert a.synthetic_bootstrap_consent=='AUTHORIZED_DISPOSABLE_BOOTSTRAP_ONLY'
        invoke('prepare','SI',marker='bootstrap-prepared-for-voluntary-boot');prepared=state();new=prepared['selected'];unchanged(initial,prepared)
        assert new!=old and prepared['booted']==old and prepared['bootId']==initial['bootId'] and prepared['modulePresent'] and prepared['profileSha256']!=initial['profileSha256']
        roots(prepared,old,new,'committed');assert prepared['runtimeHold'] is not None and prepared['record']['holdState']=='active';old_cleanup_hold()
        guest(entry+' compare',marker='NATIVE_BOOTSTRAP_EXACT_MODULE_BYTES_AND_ONE_IMPORT_PASS');custom_queue()
        print('NATIVE_BOOTSTRAP_NEXT_BOOT_PREPARED_NO_AUTO_REBOOT_PASS',flush=True)
        lab.set_network(False);shutdown();boot(online=False)
        applied=state();unchanged(initial,applied);assert applied['selected']==applied['booted']==new and applied['bootId']!=initial['bootId'] and applied['runtimeHold'] is None
        assert applied['sourceTreeSha256']==prepared['sourceTreeSha256'];roots(applied,old,new,'committed');custom_queue()
        guest("test -x /run/current-system/sw/bin/ayusos-rc4-testing-update && systemctl is-enabled --quiet ayusos-rc4-testing-check.timer && systemctl cat ayusos-rc4-testing-check.timer | grep -Fx 'OnCalendar=daily' && systemctl cat ayusos-rc4-testing-check.timer | grep -Fx 'Persistent=true' && systemctl cat ayusos-rc4-testing-check.timer | grep -Fx 'RandomizedDelaySec=2h'")
        # Timer cadence proven above; pause only in disposable offline fixture
        # to ensure no unrelated maintenance lock holder affects guard test.
        guest('systemctl stop ayusos-rc4-testing-check.timer ayusos-rc4-testing-check.service')
        guest(entry+' compare',marker='NATIVE_BOOTSTRAP_EXACT_MODULE_BYTES_AND_ONE_IMPORT_PASS');sentinel=new_cleanup_hold();equal(applied,state())
        guest(entry+' preconfirm-feed-guard',marker='NATIVE_UNCONFIRMED_FEED_FETCH_TRIPWIRE_NOT_CALLED apply');equal(applied,state())
        guest('systemctl start ayusos-rc4-testing-check.service',check=False);assert lab.last_guest_rc!=0
        guest('test ! -e /var/lib/ayusos/rc4-testing-watermark.json && test ! -e /var/lib/ayusos/rc4-testing-profile-transaction/transaction.json');equal(applied,state())
        print('NATIVE_UNCONFIRMED_ROOT_CHECK_REJECTED_PASS',flush=True)
        invoke('recover','NO',timeout=30);equal(applied,state())
        invoke('recover','SI',marker='bootstrap-booted-confirmed',timeout=30);confirmed=state();roots(confirmed,old,new,'confirmed');unchanged(applied,confirmed)
        for k in ('sourceTreeSha256','profileSha256','selected','booted','bootId','runtimeHold'):assert confirmed[k]==applied[k],k
        printer_cleanup_hold(sentinel);equal(confirmed,state())
        print('NATIVE_BOOTSTRAP_VOLUNTARY_BOOT_AND_CONFIRM_PASS',flush=True)
        gen=prepared['record']['generation'];prior='/nix/var/nix/profiles/system-'+gen+'-link'
        guest('test "$(readlink -f '+shlex.quote(prior)+')" = '+shlex.quote(old)+' && nix-env --profile /nix/var/nix/profiles/system --switch-generation '+shlex.quote(gen)+' && '+shlex.quote(old+'/bin/switch-to-configuration')+' boot')
        selected=state();assert selected['selected']==old and selected['booted']==new and selected['bootId']==applied['bootId'];unchanged(initial,selected)
        shutdown();boot(online=False);old_boot=state();assert old_boot['selected']==old_boot['booted']==old and old_boot['bootId']!=applied['bootId'];unchanged(initial,old_boot);roots(old_boot,old,new,'confirmed');custom_queue()
        invoke('recover','NO',timeout=30);equal(old_boot,state());invoke('recover','SI',marker='bootstrap-restored',timeout=120)
        final=state();assert final['selected']==final['booted']==old and final['bootId']==old_boot['bootId'] and final['runtimeHold'] is None
        unchanged(initial,final);assert final['sourceTreeSha256']==initial['sourceTreeSha256'] and final['profileSha256']==initial['profileSha256'] and not final['modulePresent'];roots(final,old,new,'restored');custom_queue()
        shutdown();lab.verify_secondary('bootstrap-final');print('NATIVE_EXACT_BOOTSTRAP_DECLINE_VOLUNTARY_BOOT_RECOVERY_PASS',flush=True)
    except BaseException:
        if lab.proc is not None and lab.control is not None:
            try:guest(entry+' state',check=False);guest('journalctl -b -u ayusos-cleanup.service -u ayusos-rc4-testing-check.service --no-pager -n 40 -o cat',check=False)
            except Exception as diagnostic:print('LAB_BOOTSTRAP_DIAGNOSTIC_UNAVAILABLE',type(diagnostic).__name__,flush=True)
        raise
    finally:
        if lab.proc is not None:lab.stop(force=True)
if __name__=='__main__':main()
