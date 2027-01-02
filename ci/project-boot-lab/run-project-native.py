"""Actual first boot, signed project preparation, voluntary boot and handoff.
No external printer, no release verdict, no use of production key.
"""
import json
import os
from pathlib import Path
import hashlib
from rc3_vm import TOOLS_MOUNT

RUNNER=r'''paths=$(nix-store -qR /run/current-system); p=$(printf '%s\n' "$paths" | grep -E '/[^/]+-python3-[0-9]+\.[0-9]+\.[0-9]+$' | while read -r p; do if test -x "$p/bin/python3"; then echo "$p/bin/python3"; break; fi; done); o=$(printf '%s\n' "$paths" | grep -E '/[^/]+-openssl-[0-9].*-bin$|/[^/]+-openssl-[0-9]+\.[0-9]+\.[0-9]+[a-z]?$' | while read -r p; do if test -x "$p/bin/openssl"; then echo "$p/bin"; break; fi; done); test -x "$p"; test -x "$o/openssl"; export PATH="$o:/run/current-system/sw/bin:/run/wrappers/bin:/run/current-system/sw/sbin"; '''

def native(lab,ui,out,qa=None,network=None,scope='signed-backend'):
    if scope!='signed-backend' or network is not None or getattr(lab,'native_network_tap',False):raise ValueError('isolated project boot only')
    out=Path(out);out.mkdir(exist_ok=False);report={'status':'NATIVE_PROJECT_LAB_NOT_RELEASE','gates':{}}
    def save(): (out/'signed-sublab.json').write_text(json.dumps(report,indent=2)+'\n')
    def boot():lab.start('installed',online=True);ui.unlock_and_login();lab.enter_root_tty(installed=True);lab.gui()
    def reboot():lab.shutdown_guest(timeout=150);boot()
    def phase(name,c,marker,timeout):
        output=lab.run_guest(c,marker=marker,timeout=timeout)
        assert marker in output
        report['gates'][name]={'status':'actual','sha256':hashlib.sha256(output.encode()).hexdigest()};save()
    lane=os.environ.get('PROJECT_LANE')
    if lane not in ('successor','rollback'):raise ValueError('explicit isolated project lane required')
    save();boot()
    phase('original-lab-trust',RUNNER+f'"$p" -B {TOOLS_MOUNT}/signed-lab.py prepare','SYNTHETIC_DISTINCT_TRUST_GENERATION_PREPARED_NO_REBOOT',4000)
    reboot()
    lab.run_guest("runuser -u rc3test -- sh -c 'printf %s synthetic-project-data > /home/rc3test/.config/ayusos-project-test.txt'")
    phase('actual-project-prepare',RUNNER+f'"$p" -B {TOOLS_MOUNT}/guest-project.py prepare','NATIVE_PROJECT_PREPARED_NO_REBOOT_PASS',4500)
    if lane=='rollback':
        phase('actual-project-rollback-prepare',RUNNER+f'"$p" -B {TOOLS_MOUNT}/guest-rollback.py prepare','NATIVE_PROJECT_ROLLBACK_OLD_SOURCE_AND_PROFILE_WITHOUT_REBOOT_PASS',2400)
        reboot()
        phase('actual-project-rollback-boot',RUNNER+f'"$p" -B {TOOLS_MOUNT}/guest-rollback.py confirm','NATIVE_PROJECT_ROLLBACK_REBOOT_OLD_PROFILE_AND_GC_GUARD_PASS',1200)
    else:
        reboot()
        phase('actual-project-boot-and-handoff',RUNNER+f'"$p" -B {TOOLS_MOUNT}/guest-project.py confirm','NATIVE_ACTUAL_PROJECT_BOOT_CONFIRM_HANDOFF_PASS',2000)
        phase('actual-epoch-first-successor-prepare',RUNNER+f'"$p" -B {TOOLS_MOUNT}/guest-successor.py prepare','NATIVE_FIRST_EPOCH_SUCCESSOR_PREPARED_NO_REBOOT_PASS',4500)
        reboot()
        phase('actual-epoch-first-successor-confirm',RUNNER+f'"$p" -B {TOOLS_MOUNT}/guest-successor.py confirm','NATIVE_FIRST_EPOCH_SUCCESSOR_CONFIRMED_AND_REPLAY_REJECTED_PASS',1500)
        phase('actual-epoch-protected-cleanup',RUNNER+f'"$p" -B {TOOLS_MOUNT}/guest-successor.py cleanup','NATIVE_POST_SUCCESSOR_GC_PRESERVES_PROJECT_ROOTS_AND_PROFILE_PASS',2400)
    if qa is not None:
        if hasattr(qa,'avatar_sha'):qa.avatar_persist()
        qa.app('desktop-persist','RC3_DESKTOP_USER_PREFERENCES_PERSIST_PASS')
        phase('desktop-customization',f'bash {TOOLS_MOUNT}/brand-runtime.sh {lab.desktop} preserve','NATIVE_CUSTOM_WALLPAPER_SURVIVED_ACTUAL_BOOT',120)
    lab.shutdown_guest(timeout=150);lab.verify_secondary('project-final');report['gates']['secondary-disk']={'status':'actual'};save()
    print('NATIVE_PROJECT_LAB_COMPLETE_NOT_RELEASE',flush=True)
