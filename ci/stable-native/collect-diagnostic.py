"""Diagnostic-only allowlist; never export guest disks or synthetic keys."""
import hashlib,json,re,shutil,sys
from pathlib import Path
src,dest=map(Path,sys.argv[1:]);dest.mkdir(mode=0o700,parents=True,exist_ok=True)
allow={'baseline.json','bios-live.txt','bios-refusal.txt','uefi-plain-live.txt','uefi-plain-installed.txt','uefi-live.txt','uefi-installed.txt',
       'native-app-checks.json','kwin-renderer.json','uefi-renderer-accelerated-installed.txt','network-server-ready.txt','native-full-status.json','synthetic-signed/signed-sublab.json',
       'synthetic-signed/native-printer-remote.txt','synthetic-signed/native-smb.txt','synthetic-signed/native-firewall.json',
       'synthetic-signed/native-power.txt','synthetic-signed/create-feed.txt','synthetic-signed/create-feed-lan.txt','synthetic-signed/create-feed-consent.txt','synthetic-signed/facts.txt','synthetic-signed/native-upstream-runtime.txt'}
if src.is_dir():
    # Deliberately separate partial receipt, never report.json. Derive even
    # after a later gate failed so actual completed observations survive.
    import importlib.util
    spec=importlib.util.spec_from_file_location('lane_report',Path(__file__).with_name('lane-report.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    lane=module.scoped(src)
    if lane is not None:
        (src/'native-lane-status.json').write_text(json.dumps(lane,sort_keys=True,indent=2)+'\n')
        allow.add('native-lane-status.json')
    # Complete native report allowed only if exact status explicitly no
    # pending and individual evidence digest matches. Never manufacture it.
    rp=src/'report.json';status=src/'native-full-status.json'
    if rp.is_file() and status.is_file() and not rp.is_symlink() and not status.is_symlink():
        obj=json.loads(rp.read_bytes());st=json.loads(status.read_bytes())
        if st.get('pending')!=[]:raise ValueError('incomplete report cannot be exported')
        for gate,evidence in obj['evidence'].items():
            if not re.fullmatch(r'[a-z0-9_]+',gate):raise ValueError('gate filename')
            p=src/(gate+'.json')
            if not p.is_file() or p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest()!=evidence['observedSha256']:
                raise ValueError('gate observation digest')
            allow.add(gate+'.json')
        allow.add('report.json')
    # Selected guest probe output/report only. Never copy serial/QMP logs
    # wholesale or any VM disk, credentials, private signing key, tools ISO.
    for rel in sorted(allow):
        p=src/rel
        if p.is_file() and not p.is_symlink() and p.stat().st_size<=1024*1024:
            target=dest/rel;target.parent.mkdir(mode=0o700,parents=True,exist_ok=True);shutil.copyfile(p,target)
    # Actual screenshots only from explicitly safe non-authentication tags.
    for fw in ('bios','uefi-plain','uefi'):
        evid=src/fw/'evidence'
        if not evid.is_dir():continue
        for p in evid.glob('*.png'):
            if p.is_file() and not p.is_symlink() and p.stat().st_size<=6*1024*1024 and re.search(r'(bios-live-no-installer-partition|first-offline-desktop|native-update-availability-notification|native-magic|native-current-avatar|native-hacker|native-thunderbird|native-panel-default|native-synthetic|native-smb-share|native-smb-copy|actual-notification-opens-consent|actual-default-cancel-consent|actual-result-info|actual-manual-check-menu|actual-status-menu-action|actual-status-menu-title|actual-status-menu-accept|actual-status-menu-not-open|actual-status-command-verified|actual-status-command-unverified|actual-consent-cancel|actual-explicit-confirm|hp-native-window|native-scanner-(?:chooser-title|chooser|synthetic-device|test-zero|confirm-test-zero|entry)|bazaar-remove-unverified|offline-(?:qbit|writer)-(?:characteristic-ui|ui-unrecognized)|brand)',p.name):
                target=dest/fw/p.name;target.parent.mkdir(mode=0o700,exist_ok=True);shutil.copyfile(p,target)
files={p.relative_to(dest).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in dest.rglob('*') if p.is_file()}
(dest/'EVIDENCE.json').write_text(json.dumps({'status':'DIAGNOSTIC_ONLY_NOT_RELEASE','files':files},sort_keys=True,indent=2)+'\n')
