"""Private combined installed RC4 channel test prototype, not executable in production.

Requires reviewed channel checkpoint + exact fixture media. No unattended authorization
on a real system. This script is never part of a production image or update package.
"""
import argparse,json,re,shlex,sys,time
from pathlib import Path
from host_adapter import installed_adapter

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--qa-dir',required=True)
    p.add_argument('--image',required=True);p.add_argument('--image-sha',required=True)
    p.add_argument('--work',required=True);p.add_argument('--tools-iso',required=True);p.add_argument('--tools-sha',required=True)
    a=p.parse_args()
    sys.path.insert(0,a.qa_dir)
    import rc3_vm as qa
    lab=installed_adapter(qa)(a.image,a.image_sha,a.work,a.tools_iso,a.tools_sha,6144)
    state_script='python3 -B /mnt/guest/guest_fixture.py'
    def guest(cmd,timeout=60,marker=None,check=True):
        return lab.run_guest(cmd,timeout=timeout,marker=marker,check=check,mount_tools=False)
    def state():
        out=guest(state_script+" state",marker="LAB_STATE=")
        m=re.search(r"LAB_STATE=(\{[^\n]+\})",out)
        if not m:raise RuntimeError('No real source/profile evidence')
        return json.loads(m.group(1))
    def user(cmd,timeout=60,marker=None,check=True):
        env="HOME=/home/rc4lab USER=rc4lab XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus DISPLAY=:0 XAUTHORITY=/home/rc4lab/.Xauthority"
        return guest("runuser -u rc4lab -- env "+env+" bash -c "+shlex.quote(cmd),timeout,marker,check)
    def rootwrap():
        out=guest("p=$(nix-store -qR /run/current-system | grep -E '/[^/]+-ayusos-rc4-testing-transaction$'); test -x \"$p/bin/ayusos-rc4-testing-transaction\" && echo LAB_ROOT_WRAPPER=$p/bin/ayusos-rc4-testing-transaction",marker="LAB_ROOT_WRAPPER=")
        m=re.search(r"LAB_ROOT_WRAPPER=(/nix/store/[a-z0-9]+-ayusos-rc4-testing-transaction/bin/ayusos-rc4-testing-transaction)",out)
        if not m:raise RuntimeError('No actual immutable channel entry')
        return m.group(1)
    def timer():
        out=guest("systemctl cat ayusos-rc4-testing-check.timer")
        assert all(x in out for x in ("OnCalendar=daily","Persistent=true","RandomizedDelaySec=2h")),out
        poll=user("systemctl --user cat ayusos-rc4-testing-notify.timer")
        assert "OnUnitInactiveSec=60s" in poll,poll
        return [l for l in out.splitlines() if l.startswith(("OnCalendar=","Persistent=","RandomizedDelaySec="))]
    def wait_check_done():
        user("for i in $(seq 1 90); do s=$(systemctl --user show ayusos-rc4-testing-notify.service -p ActiveState --value); case \"$s\" in inactive|failed) exit 0;; esac; sleep 2; done; exit 1",timeout=190)
    def desktop_request(op,*,wait=True):
        assert op in ('check','gui')
        user("d=$XDG_RUNTIME_DIR/rc4-lab-desktop; test -s \"$d/ready\" && test ! -e \"$d/request\" && rm -f \"$d/response\" && printf '%s\\n' "+op+" > \"$d/request.tmp\" && mv \"$d/request.tmp\" \"$d/request\"")
        if wait:
            out=user("d=$XDG_RUNTIME_DIR/rc4-lab-desktop; for i in $(seq 1 100); do if test -s \"$d/response\"; then echo LAB_DESKTOP_RC=$(cat \"$d/response\"); exit 0; fi; sleep 1; done; exit 1",timeout=110,marker="LAB_DESKTOP_RC=")
            result=int(re.search(r"LAB_DESKTOP_RC=(\d+)",out).group(1))
            if op=='check':
                guest("systemctl show ayusos-rc4-testing-check.service -p Result -p ExecMainStatus -p ActiveState --no-pager && journalctl -b -u ayusos-rc4-testing-check.service -u rc4-lab-feed.service --no-pager -n 16 -o cat",timeout=30,check=False)
            return result
    def notice():
        out=guest("echo LAB_NOTICE=$(cat /var/lib/ayusos/rc4-testing-notice.json)",marker="LAB_NOTICE=")
        return json.loads(re.search(r"LAB_NOTICE=(\{[^\n]+\})",out).group(1))
    def monitor():
        return user("cat ~/rc4-lab-notice-monitor.log",timeout=30)
    def count_available():
        # Count actual title payload only, not host command echoes.
        return sum("Actualización de AyusOS TESTING disponible" in l and "STRING" in l for l in monitor().splitlines())
    def wait_available():
        end=time.monotonic()+80
        while time.monotonic()<end:
            if count_available()==1:return
            time.sleep(2)
        raise RuntimeError("No unique real availability notification")
    def wait_anchored_action(label,app,timeout=35,tag=None,expected_mode=None):
        # Both observations are fresh. Standalone token grouping and popup/dialog
        # context must agree; never choose a body-word or stale coordinate.
        from ocr_guard import observed_action,stable_action
        deadline=time.monotonic()+timeout
        last_error='Control not observed'
        def native_dialog_identity():
            out=guest(state_script+" dialog-context",timeout=30,check=False)
            if lab.last_guest_rc!=0:raise ValueError('Foreground native consent identity not verified')
            m=re.search(r'LAB_NATIVE_FOREGROUND_ZENITY_CONTEXT_PASS (0x[0-9a-f]+) (\\d+) (notification|manual)',out)
            if not m:raise ValueError('No real native foreground consent process')
            identity=m.groups()
            if expected_mode is not None and identity[-1]!=expected_mode:
                raise ValueError("Dialog is not from requested notification/manual entry")
            return identity
        while time.monotonic()<deadline:
            try:
                first=lab.screen()
                path=lab.work/'ocr-action-current.png';first.save(path)
                a=observed_action(path,app,label)
                identity=native_dialog_identity() if app=='zenity' else None
                time.sleep(0.35)
                second=lab.screen();second.save(path)
                b=observed_action(path,app,label)
                if app=='zenity' and native_dialog_identity()!=identity:
                    raise ValueError('Native foreground dialog identity changed')
                stable_action(a,b)
                if tag:
                    lab.snap_no+=1
                    second.save(lab.evidence/f'{lab.snap_no:03d}-{tag}.png')
                print('NATIVE_ACTUAL_ANCHORED_UI_CONTROL',app,label, b.center,flush=True)
                return b.center
            except ValueError as exc:
                last_error=str(exc)
                time.sleep(0.5)
        lab.screen('actual-anchored-control-timeout')
        raise RuntimeError(last_error)
    def click_exact(label,app,expected_mode=None):
        # Actual rendered UI, not a forged D-Bus signal or hidden test hook.
        x,y=wait_anchored_action(label,app,timeout=20 if app=='xfce4-notifyd' else 45,tag='actual-anchored-button',expected_mode=expected_mode)
        lab.click(x,y)
        return 'observed-contextual-ocr'
    def assert_same(a,b):
        for k in ("profile","booted","bootId","sourceDigest","otherSourceDigest","peripherals","journal"):
            assert a[k]==b[k],(k,a[k],b[k])
    def queue():
        guest("lpstat -d | grep -F rc4-lab-existing && lpstat -v rc4-lab-existing | grep -F socket://127.0.0.1:9100")
    def boot():
        lab.start("installed");lab.gui()
        user("for i in $(seq 1 60); do d=$XDG_RUNTIME_DIR/rc4-lab-desktop; if test -s \"$d/ready\" && pgrep -u rc4lab xfce4-panel >/dev/null; then s=$(cat \"$d/ready\"); test \"$(loginctl show-session \"$s\" -p Active --value)\" = yes && test \"$(loginctl show-session \"$s\" -p Remote --value)\" = no && echo LAB_REAL_ACTIVE_DESKTOP && exit 0; fi; sleep 2; done; exit 1",timeout=130,marker="LAB_REAL_ACTIVE_DESKTOP")
    def shutdown():lab.shutdown_guest(timeout=150)
    def start_feed():
        guest("systemd-run --unit rc4-lab-feed --property=Type=simple "+state_script+" serve")
        guest("for i in $(seq 1 30); do curl --fail --silent https://127.0.0.1:18443/rc4-testing/release.json >/dev/null && exit 0; sleep 1; done; exit 1")
    try:
        boot();initial=state()
        assert initial['profile']==initial['booted'] and not initial['journal']
        # Existing dummy queue is state-preservation evidence; no physical
        # device contacted or print job sent in this channel test.
        guest("lpinfo -m | grep -F drv:///sample.drv/deskjet.ppd && lpadmin -p rc4-lab-existing -E -v socket://127.0.0.1:9100 -m drv:///sample.drv/deskjet.ppd -o printer-is-shared=false && lpadmin -d rc4-lab-existing")
        queue()
        guest(state_script+" bootstrap-stage",timeout=2700,marker="LAB_BOOTSTRAP_BUILT_NO_MUTATION")
        assert_same(initial,state())
        # Exact explicit synthetic opt-in for temporary disposable fixture.
        guest(state_script+" bootstrap-commit SYNTHETIC_LAB_OPT_IN",timeout=2700,marker="LAB_BOOTSTRAP_NEXT_BOOT_PREPARED_NO_RESTART")
        prepared_bootstrap=state()
        assert prepared_bootstrap['booted']==initial['booted'] and prepared_bootstrap['bootId']==initial['bootId'] and prepared_bootstrap['profile']!=initial['profile']
        shutdown();boot()
        baseline=state()
        assert baseline['profile']==baseline['booted']==prepared_bootstrap['profile'] and baseline['peripherals']==initial['peripherals']
        queue()
        wrapper=rootwrap();schedule=timer()
        # Real notification server/method calls in actual synthetic user bus.
        user("busctl --user status org.freedesktop.Notifications")
        user("test -s $XDG_RUNTIME_DIR/rc4-lab-desktop/ready && systemd-run --user --unit rc4-lab-notice-monitor --collect --property=StandardOutput=append:/home/rc4lab/rc4-lab-notice-monitor.log busctl --user monitor org.freedesktop.Notifications")
        user("systemctl --user is-active --quiet rc4-lab-notice-monitor.service")
        guest(state_script+" feed 1 corrupt",marker="LAB_FEED_SEQUENCE")
        start_feed()
        guest(state_script+" preflight 1 invalid",marker="LAB_NATIVE_INVALID_SIGNATURE_REJECT_PASS")
        rc=desktop_request('check'); status=notice()
        assert rc!=0 and status['status']=='error'
        user("systemctl --user start ayusos-rc4-testing-notify.service")
        wait_check_done()
        assert count_available()==0
        assert_same(baseline,state());assert state()['watermark'] is None
        guest(state_script+" feed 5 pending",marker="LAB_FEED_SEQUENCE")
        guest(state_script+" preflight 5",marker="LAB_NATIVE_SIGNED_PENDING_READONLY_PASS")
        rc=desktop_request('check'); status=notice()
        assert rc==0 and status['status']=='pending',(rc,status)
        pending=state()['watermark'];assert pending['sequence']==5
        assert_same(baseline,state())
        user("systemctl --user start ayusos-rc4-testing-notify.service")
        assert count_available()==0
        guest(state_script+" feed 4",marker="LAB_FEED_SEQUENCE")
        rc=desktop_request('check'); status=notice()
        assert rc!=0 and status['status']=='error'
        assert state()['watermark']==pending
        assert_same(baseline,state())
        print("NATIVE_PENDING_WATERMARK_ANTI_REPLAY_PASS")
        guest(state_script+" feed 6",marker="LAB_FEED_SEQUENCE")
        assert desktop_request('check')==0
        preview=notice();digest=preview['sha256']
        assert preview['status']=='available' and preview['sequence']==6 and re.fullmatch('[a-f0-9]{64}',digest)
        user("systemctl --user start --no-block ayusos-rc4-testing-notify.service")
        wait_available();assert_same(baseline,state())
        lab.screen("actual-availability-notification")
        mode=click_exact("Actualizar","xfce4-notifyd")
        wait_anchored_action("Más tarde","zenity",timeout=60,tag="notification-opens-consent",expected_mode="notification")
        assert "ActionInvoked" in monitor(),"No actual notification server action signal"
        print("NATIVE_NOTIFICATION_ACTION_OPENED_CONSENT",mode,flush=True)
        assert_same(baseline,state())
        click_exact("Más tarde","zenity",expected_mode="notification");wait_check_done()
        assert_same(baseline,state())
        user("cat ~/.cache/ayusos-rc4-testing/seen.json",marker=digest)
        assert desktop_request('check')==0
        user("systemctl --user start ayusos-rc4-testing-notify.service")
        wait_check_done()
        assert count_available()==1 and timer()==schedule
        assert_same(baseline,state())
        print("NATIVE_NOTIFICATION_DEDUP_NO_AUTO_APPLY_PASS")
        # Actual manual menu's executable entry, then real explicit GUI
        # confirmation and PolKit authentication in synthetic lab session.
        desktop_request('gui',wait=False)
        wait_anchored_action("Actualizar","zenity",timeout=60,tag="manual-consent",expected_mode="manual")
        click_exact("Actualizar","zenity",expected_mode="manual")
        lab.wait_text(r"autenticacion|authentication|contrasena|password",timeout=60,tag="actual-polkit-prompt")
        # Only the already-known disposable fixture password; no real user secret.
        lab.type_text("RC4-disposable-local-fixture-only");lab.key("ret")
        # Actual transaction must complete, not inferred from dialog.
        guest("for i in $(seq 1 1350); do p=/var/lib/ayusos/rc4-testing-profile-transaction/transaction.json; if test -f \"$p\" && grep -q '\"phase\":\"committed\"' \"$p\"; then echo LAB_TRANSACTION_COMMITTED; exit 0; fi; sleep 2; done; exit 1",
              timeout=2700,marker="LAB_TRANSACTION_COMMITTED")
        prepared=state()
        assert prepared['bootId']==baseline['bootId'] and prepared['booted']==baseline['booted'] and prepared['profile']!=baseline['profile']
        assert prepared['otherSourceDigest']==baseline['otherSourceDigest'] and prepared['journal']
        lab.wait_text(r"actualizacion preparada",timeout=60,tag="actual-prepared")
        print("NATIVE_CHANNEL_PREPARED_NO_AUTO_REBOOT_PASS")
        shutdown();boot()
        applied=state()
        assert applied['profile']==applied['booted']==prepared['profile'] and applied['bootId']!=baseline['bootId']
        assert applied['peripherals']=="f7d88151686dfaa78543a56fdf275d906746f7d4a4d70600fed124447059f433" and applied['otherSourceDigest']==baseline['otherSourceDigest']
        guest("systemctl is-active --quiet avahi-daemon.service")
        queue();start_feed()
        # Deliberately reject same signed delivery in actual root entry.
        guest(shlex.quote(rootwrap())+" apply "+digest,check=False)
        assert lab.last_guest_rc!=0
        assert_same(applied,state())
        # Actual GRUB generation selection then voluntary boot, not profile-only.
        old=baseline['profile']
        guest("g=$(for p in /nix/var/nix/profiles/system-*-link; do if test \"$(readlink -f \"$p\")\" = "+shlex.quote(old)+"; then basename \"$p\" | cut -d- -f2; fi; done); test -n \"$g\" && nix-env --profile /nix/var/nix/profiles/system --switch-generation \"$g\" && "+shlex.quote(old+"/bin/switch-to-configuration")+" boot")
        old_selected=state();assert old_selected['profile']==old and old_selected['booted']==applied['booted']
        shutdown();boot()
        old_boot=state();assert old_boot['profile']==old_boot['booted']==old
        guest(shlex.quote(rootwrap())+" restore-source "+digest,marker="source-restored")
        final=state();assert final['peripherals']==baseline['peripherals'] and final['otherSourceDigest']==baseline['otherSourceDigest']
        assert final['profile']==final['booted']==old
        queue()
        shutdown();lab.verify_secondary("final")
        print("NATIVE_RC4_CHANNEL_NOTIFICATION_UPDATE_AND_ROLLBACK_PASS")
    except BaseException:
        if lab.proc is not None and lab.control is not None:
            try:
                guest("journalctl -b -u ayusos-rc4-testing-check.service -u rc4-lab-feed.service --no-pager -n 60 -o cat",timeout=30,check=False)
                guest("systemctl show ayusos-rc4-testing-check.service -p Result -p ExecMainStatus -p ActiveState --no-pager; cat /var/lib/ayusos/rc4-testing-notice.json 2>/dev/null || true",timeout=30,check=False)
            except Exception as diagnostic:
                print('LAB_DIAGNOSTIC_UNAVAILABLE',type(diagnostic).__name__,flush=True)
        raise
    finally:
        if lab.proc is not None:lab.stop(force=True)
if __name__=="__main__":main()
