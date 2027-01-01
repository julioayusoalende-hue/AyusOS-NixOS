#!/usr/bin/env python3
"""One native KDE isolated HP simulator repair validation; no release approval."""
import argparse, json, os, re, subprocess, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'rc4-qa'))
import rc3_vm
from rc3_vm import Lab, Calamares, TOOLS_MOUNT
BASE=Path(__file__).resolve().parent
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--iso',required=True);p.add_argument('--sha256',required=True)
    p.add_argument('--tools-iso',required=True);p.add_argument('--work',required=True);p.add_argument('--report',required=True)
    a=p.parse_args()
    assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
    # Add only an extra isolated TAP NIC to known harness QEMU process.
    real_popen=subprocess.Popen
    def popen(cmd,*args,**kw):
        if isinstance(cmd,list) and cmd and cmd[0]=='qemu-system-x86_64':
            cmd=list(cmd)+['-netdev','tap,id=hpnet,ifname=hp-lab-tap,script=no,downscript=no',
                '-device','virtio-net-pci,id=hpnic,netdev=hpnet,mac=52:54:00:ab:cd:02']
        return real_popen(cmd,*args,**kw)
    rc3_vm.subprocess.Popen=popen
    lab=Lab(a.iso,'kde',a.work,a.tools_iso,expected_sha=a.sha256,memory=6144)
    ui=Calamares(lab);report=Path(a.report)
    result=dict(commit='53ce7e0708052729b4689f26026750c5a652d9e9',tree='4d89607e50c7f4b23a685efd40ad3bdf6ce8e420',
        candidate='7f7dd6fef2736da46c240dd8deda2d10c5cad053',edition='kde',
        isoSha256=lab.iso_sha,status='UNSIGNED LAB REPORT; NOT RELEASE APPROVAL',gates={})
    def save():report.write_text(json.dumps(result,indent=2)+'\n')
    def phase(name,marker,timeout=300,cut=False):
        result['gates'][name]='started';save()
        print('HP_GATE_BEGIN',name,flush=True)
        text=lab.run_guest(f'bash {TOOLS_MOUNT}/hp-native/service.sh {name}',timeout=timeout,check=False)
        success=(lab.last_guest_rc!=0 if cut else lab.last_guest_rc==0) and marker in text
        if not success:raise RuntimeError(f'{name} failed exit={lab.last_guest_rc}, marker={marker}')
        result['gates'][name]='pass';save();print('HP_GATE_PASS',name,flush=True)
    def counter(mode):
        text=lab.run_guest(f'bash {TOOLS_MOUNT}/hp-native/discovery.sh counters {mode}',timeout=30)
        match=re.search(r'^HP_COUNTER=(\d+),(\d+)$',text,re.M)
        if not match:raise RuntimeError('No real firewall counter evidence: '+mode)
        return tuple(map(int,match.groups()))
    def packet(mode,accepted):
        before=counter(mode)
        subprocess.run(['sudo','ip','netns','exec','hp-lab-sim','/usr/bin/python3',str(BASE/'send_packet.py'),mode],check=True)
        after=counter(mode)
        if accepted:
            if after[0]<before[0]+3:raise AssertionError(f'Native allow counter not incremented {mode}: {before}->{after}')
        else:
            if after[0]!=before[0] or after[1]<before[1]+3:
                raise AssertionError(f'Native reject counter not proven {mode}: {before}->{after}')
        result['gates'][mode]={'status':'pass','before':before,'after':after};save()
        print('HP_NATIVE_PACKET_COUNTER_PASS',mode,before,after,flush=True)
    def boot():lab.start('installed',online=True);ui.unlock_and_login();lab.enter_root_tty(installed=True)
    def shutdown():lab.shutdown_guest(timeout=150)
    try:
        result['gates']['exact-install']='started';save()
        lab.start('live',online=True);ui.install();ui.wait_finished(timeout=4200);shutdown()
        lab.verify_secondary();boot()
        text=lab.run_guest(f'bash {TOOLS_MOUNT}/guest-validate.sh kde',timeout=300,check=False)
        if 'UEFI_LUKS2_BTRFS_FACTORY_PASS' not in text or 'GRAPHICAL_RC3TEST_LOGIN_PASS' not in text:
            raise RuntimeError('Actual encrypted installation or graphical login absent')
        result['gates']['exact-install']='pass';save()
        phase('prepare-cut','HP_NATIVE_CONTROLLED_EXIT_BEFORE_COMMITTED',timeout=2700,cut=True)
        phase('preboot','HP_NATIVE_ACTUAL_SOURCE_AND_NEXT_BOOT_PREPARED_NO_AUTO_REBOOT')
        shutdown();boot()
        phase('adopt','HP_NATIVE_VOLUNTARY_NEW_BOOT_RECOVERY_COMMITTED')
        result['gates']['isolated-network-simulator']='started';save()
        lab.run_guest(f'bash {TOOLS_MOUNT}/hp-native/discovery.sh configure-and-discover',timeout=300,
                      marker='HP_NATIVE_ACTUAL_AVAHI_IPV4_IPV6_NSS_CUPS_IPP_PASS')
        result['gates']['isolated-network-simulator']='pass';save()
        subprocess.run(['bash',str(BASE/'network.sh'),'stop-simulator'],check=True)
        for mode,allowed in (('v4-bad',False),('v4-good',True),('v6-bad',False),('v6-good',True),('v4-mcast',True),('v6-mcast',True)):
            packet(mode,allowed)
        phase('select-old','HP_NATIVE_OLD_NEXT_BOOT_EXPLICITLY_SELECTED')
        shutdown();boot()
        phase('restored','HP_NATIVE_PREVIOUS_REAL_BOOT_SOURCE_RESTORED_HARDWARE_LOCK_UNCHANGED')
        shutdown();lab.verify_secondary('final')
        result['gates']['secondary-final']='pass';save()
    except BaseException as e:
        result['failure']=str(e)[:1000]
        for k,v in list(result['gates'].items()):
            if v=='started':result['gates'][k]='failed'
        save();raise
    finally:
        if lab.proc is not None:lab.stop(force=True)
    print('HP_NATIVE_KDE_PASS',flush=True)
if __name__=='__main__':main()
