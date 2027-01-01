#!/usr/bin/env python3
"""Actual RC4 encrypted install + candidate service in ephemeral hosted VM only."""
import argparse, json, os, sys, traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'rc4-qa'))
from rc3_vm import Lab, Calamares, TOOLS_MOUNT

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--iso',required=True);p.add_argument('--sha256',required=True)
    p.add_argument('--desktop',required=True);p.add_argument('--tools-iso',required=True)
    p.add_argument('--work',required=True);p.add_argument('--report',required=True)
    a=p.parse_args()
    lab=Lab(a.iso,a.desktop,a.work,a.tools_iso,expected_sha=a.sha256,memory=6144)
    ui=Calamares(lab)
    report=Path(a.report)
    result=dict(commit='53ce7e0708052729b4689f26026750c5a652d9e9',tree='4d89607e50c7f4b23a685efd40ad3bdf6ce8e420',
                candidate='d18422e95cee51cef00b6e1bff3e8f5272acf2a3',
                edition=a.desktop,isoSha256=lab.iso_sha,status='UNSIGNED LAB REPORT; NOT RELEASE APPROVAL',
                gates={})
    def save(): report.write_text(json.dumps(result,indent=2)+'\n')
    def phase(name,marker,timeout=300,cut=False):
        result['gates'][name]='started';save()
        print('STABLE_GATE_BEGIN',name,flush=True)
        text=lab.run_guest(f'bash {TOOLS_MOUNT}/stable-native/service.sh {name}',timeout=timeout,check=False)
        success=(lab.last_guest_rc!=0 if cut else lab.last_guest_rc==0) and marker in text
        if not success: raise RuntimeError(f'{name} failed: exit={lab.last_guest_rc}, marker={marker}')
        result['gates'][name]='pass';save();print('STABLE_GATE_PASS',name,flush=True)
    def boot():
        lab.start('installed',online=True);ui.unlock_and_login();lab.enter_root_tty(installed=True)
    def shutdown(): lab.shutdown_guest(timeout=150)
    try:
        result['gates']['exact-install']='started';save()
        lab.start('live',online=True);ui.install();ui.wait_finished(timeout=4200);shutdown()
        lab.verify_secondary()
        boot()
        text=lab.run_guest(f'bash {TOOLS_MOUNT}/guest-validate.sh {a.desktop}',timeout=300,check=False)
        if 'UEFI_LUKS2_BTRFS_FACTORY_PASS' not in text or 'GRAPHICAL_RC3TEST_LOGIN_PASS' not in text:
            raise RuntimeError('Actual encrypted installation or graphical login absent')
        result['gates']['exact-install']='pass';save()
        phase('init','STABLE_NATIVE_SYNTHETIC_BASELINE_PREPARED',timeout=2700)
        shutdown();boot()
        phase('prepare-cut','STABLE_NATIVE_CONTROLLED_PROCESS_EXIT_AFTER_DURABLE_COMMIT',timeout=2700,cut=True)
        phase('recover','STABLE_NATIVE_ACTUAL_TRANSACTION_RECOVERY_NO_AUTO_REBOOT')
        shutdown();boot()
        phase('new-boot','STABLE_NATIVE_VOLUNTARY_NEW_BOOT_NATIVE_PACKAGE_PRESENT')
        phase('select-old','STABLE_NATIVE_EXPLICIT_BASELINE_BOOT_SELECTED')
        shutdown();boot()
        phase('old-boot','STABLE_NATIVE_REAL_PRIOR_BOOT_ROLLBACK_HELD')
        phase('select-new','STABLE_NATIVE_EXPLICIT_TARGET_BOOT_SELECTED')
        shutdown();boot()
        phase('confirm','STABLE_NATIVE_CONFIRM_RELEASES_ONLY_AUX_ROOTS')
        # Remove synthetic private key; evidence includes neither keys nor disks.
        lab.run_guest('rm -f -- /var/lib/ayusos/stable-native-lab/private.pem')
        shutdown();lab.verify_secondary('final')
        result['gates']['secondary-final']='pass';save()
    except BaseException as e:
        result['failure']=str(e)[:1000]
        for k,v in list(result['gates'].items()):
            if v=='started':result['gates'][k]='failed'
        save()
        raise
    finally:
        if lab.proc is not None:lab.stop(force=True)
    print('STABLE_NATIVE_MATRIX_EDITION_PASS',a.desktop,flush=True)
if __name__=='__main__':main()
