#!/usr/bin/env python3
"""Actual first-install baseline, NOT full gate or publication permission."""
import argparse,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
from adapt_rc4 import main as adapt

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()
def main():
    p=argparse.ArgumentParser()
    for name in ('source','profile','lane','identity','lock-sha','artifact-sha','iso','out'):
        p.add_argument('--'+name,required=True)
    p.add_argument('--signed-sublab',action='store_true')
    p.add_argument('--full-gate',action='store_true')
    p.add_argument('--diagnostic-scope',choices=('full','signed-core','signed-backend','gui-consent','gui','lan','kwin-renderer'),default='full')
    a=p.parse_args()
    if a.profile not in ('kde','xfce') or a.lane!='first-stable':raise ValueError('baseline first stable only')
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('RUNNER_ENVIRONMENT')!='github-hosted':raise ValueError('disposable hosted runner only')
    out=Path(a.out).resolve()
    if out.exists():
        if not out.is_dir() or any(out.iterdir()):raise ValueError('nonempty output')
    else:out.mkdir(mode=0o700,parents=True)
    if a.full_gate and not a.signed_sublab:raise ValueError('full gate requires native signed sublab')
    if a.diagnostic_scope=='kwin-renderer':
        if a.profile!='kde' or a.signed_sublab or a.full_gate:raise ValueError('KDE renderer read-only diagnostic only')
    elif a.diagnostic_scope!='full' and (not a.signed_sublab or a.full_gate):raise ValueError('separate lane cannot issue full report')
    source=Path(a.source).resolve();iso=Path(a.iso).resolve()
    remote_source_commit=subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()
    if subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD^{tree}'],text=True).strip()!='ec861e110633bdf9319ceb9c25671a51bd6a061e':
        raise ValueError('not exact audited source tree')
    assert sha(iso)==a.artifact_sha and sha(source/'flake.lock')==a.lock_sha
    # Target installer deliberately drops unused Home Manager input and emits
    # exact deterministic reduced lock. Compare that installed lock, while
    # retaining the original source-lock hash in the report.
    full=json.loads((source/'flake.lock').read_bytes())
    reduced={'nodes':{'root':{'inputs':{'nixpkgs':'nixpkgs'}},'nixpkgs':full['nodes']['nixpkgs']},'root':'root','version':7}
    installed_lock_sha=hashlib.sha256((json.dumps(reduced,indent=2)+'\n').encode()).hexdigest()
    def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
    names=json.loads((source/'config/stable-source-paths.json').read_bytes())
    assert names==sorted(set(names)) and all((source/n).is_file() and source in (source/n).resolve().parents for n in names)
    sha_raw=lambda x:hashlib.sha256(x).hexdigest()
    initial_triple=dict(nixpkgsSha256=sha_raw(canonical(full['nodes']['nixpkgs']['locked'])),
        managedSha256=sha(source/'config/managed-packages.json'),sourceSha256=sha_raw(canonical({n:sha(source/n) for n in names})))
    cfg=source/'config/stable-channel.json';cfgsha=sha(cfg)
    obj=json.loads(cfg.read_bytes());assert obj['schemaVersion']==4 and obj['channel']=='STABLE' and obj['autoApply'] is True
    assert sha(source/'config/stable-public.pem')=='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
    assert iso.name==f'AyusOS-NixOS-1.0-STABLE-{a.profile}.iso'
    assert json.loads((source/'config/testing-channel.json').read_bytes()) is None
    h=Path(__file__).resolve().parent
    gen=out/'transient-harness';adapt(h/'prior-rc4',gen,remote_source_commit)
    shutil.copyfile(h/'validate-installed.sh',gen/'guest-tools/validate-installed.sh')
    shutil.copyfile(h/'bios-preflight.py',gen/'guest-tools/bios-preflight.py')
    shutil.copyfile(source/'installer/modules/ayusos-preflight/main.py',gen/'guest-tools/bios-preflight-source.py')
    if a.signed_sublab:
        shutil.copyfile(h/'signed-lab.py',gen/'guest-tools/signed-lab.py')
        shutil.copyfile(h/'brand-runtime.sh',gen/'guest-tools/brand-runtime.sh')
        shutil.copyfile(h/'network-guest.sh',gen/'guest-tools/network-guest.sh')
        shutil.copyfile(h/'power-test.sh',gen/'guest-tools/power-test.sh')
        shutil.copyfile(h/'flatpak-runtime.py',gen/'guest-tools/flatpak-runtime.py')
        if a.diagnostic_scope=='lan':
            for name in ('guest-lan.sh','guest-lan-server.sh'):shutil.copyfile(h/name,gen/'guest-tools'/name)
    if a.diagnostic_scope=='kwin-renderer':shutil.copyfile(h/'kwin-renderer-probe.py',gen/'guest-tools/kwin-renderer-probe.py')
    tools=out/'tools.iso'
    subprocess.run(['xorriso','-as','mkisofs','-r','-J','-V','RC3LAB','-o',str(tools),str(gen/'guest-tools')],check=True)
    sys.path.insert(0,str(gen))
    from rc3_vm import Lab,Calamares,TOOLS_MOUNT
    report=dict(status='INCOMPLETE_ACTUAL_FIRST_INSTALL_BASELINE_ONLY_NOT_RELEASE',identity=a.identity,
        source=remote_source_commit,profile=a.profile,scope=a.diagnostic_scope,artifactSha256=a.artifact_sha,lockSha256=a.lock_sha,installedLockSha256=installed_lock_sha,initialSourceState=initial_triple,observations={})
    def save(): (out/'baseline.json').write_text(json.dumps(report,indent=2)+'\n')
    def phase(lab,label,fw,variant,mode,markers):
        text=lab.run_guest(f"bash {TOOLS_MOUNT}/validate-installed.sh {a.profile} {fw} {mode} {installed_lock_sha} {cfgsha} {initial_triple['nixpkgsSha256']} {initial_triple['managedSha256']} {initial_triple['sourceSha256']} {variant}",timeout=400,check=False)
        if lab.last_guest_rc!=0 or not all(m in text for m in markers):raise RuntimeError('Actual probe failed '+fw+' '+mode)
        path=out/f'{label}-{mode}.txt';path.write_text(text)
        report['observations'][label+'-'+mode]=dict(sha256=sha(path),markers=markers);save()
    save()
    variants=(('bios','bios','refuse'),('uefi-plain','uefi','plain'),('uefi','uefi','encrypted')) if a.diagnostic_scope=='full' else (('uefi','uefi','encrypted'),)
    for label,fw,variant in variants:
        lab=Lab(iso,a.profile,out/label,tools,expected_sha=a.artifact_sha,memory=6144,firmware=fw,encrypted=variant=='encrypted')
        ui=Calamares(lab)
        try:
            if fw=='bios':
                # Independent blank reference logical disk. First compare
                # before actual Live boot, second after clean shutdown.
                # Never launch installer UI or submit a partition job in BIOS.
                ref=lab.work/'blank-reference.qcow2'
                subprocess.run(['qemu-img','create','-f','qcow2',str(ref),'64G'],check=True)
                def compare_main():
                    assert lab.proc is None
                    subprocess.run(['qemu-img','compare','-q','-f','qcow2','-F','qcow2',str(lab.main),str(ref)],check=True)
                compare_main()
            lab.start('live',online=True)
            lab.wait_text(r'instalar|install|bienvenid[ao]|welcome',timeout=200)
            lab.enter_root_tty(installed=False)
            phase(lab,label,fw,variant,'live',[f'NATIVE_LIVE_{fw.upper()}_NO_PROPRIETARY_PASS'])
            if fw=='bios':
                cmd=fr"""p=$(nix-store -qR /run/current-system | grep -E '/[^/]+-python3-[0-9]+\.[0-9]+\.[0-9]+$' | while read -r p; do if test -x "$p/bin/python3"; then echo "$p/bin/python3"; break; fi; done); test -x "$p"; "$p" {TOOLS_MOUNT}/bios-preflight.py {a.profile}"""
                marker='NATIVE_BIOS_ACTUAL_INSTALLED_PREFLIGHT_REFUSAL_WITHOUT_PARTITION'
                text=lab.run_guest(cmd,timeout=300,marker=marker)
                lab.gui();lab.screen('bios-live-no-installer-partition')
                lab.shutdown_guest(timeout=150);compare_main();lab.verify_secondary('refusal')
                disk_marker='NATIVE_BIOS_MAIN_SECONDARY_UNCHANGED_PASS'
                path=out/'bios-refusal.txt';path.write_text(text+'\n'+disk_marker+'\n')
                report['observations']['bios-refusal']=dict(sha256=sha(path),markers=[marker,disk_marker]);save()
                for disk in (lab.main,lab.backup,ref):
                    assert disk.parent==lab.work and disk.is_file() and not disk.is_symlink();disk.unlink()
                continue
            lab.gui();ui.install();ui.wait_finished(timeout=4200);lab.shutdown_guest(timeout=150)
            lab.verify_secondary()
            lab.start('installed',online=False);ui.unlock_and_login();lab.enter_root_tty(installed=True)
            phase(lab,label,fw,variant,'installed',[
                'NATIVE_UEFI_LUKS2_BTRFS_GRUB_PASS' if variant=='encrypted' else 'NATIVE_UEFI_PLAIN_BTRFS_GRUB_PASS',
                'NATIVE_READONLY_STORE_INSTALL_WRITABLE_SECURE_CONFIG_PASS',
                'NATIVE_ACTUAL_MANAGED_CATALOGUE_AND_STABLE_TRUST_PASS',
                'NATIVE_OFFLINE_REAL_DESKTOP_AND_ORIGINAL_CHANNEL_TIMER_PASS'])
            lab.gui();lab.screen(f'{label}-first-offline-desktop')
            if a.diagnostic_scope=='kwin-renderer':
                from kwin_renderer_scope import observe, host_rendernode
                evidence={'scope':'kwin-renderer','status':'DIAGNOSTIC_ONLY_NOT_RELEASE','source':remote_source_commit,'artifactSha256':a.artifact_sha,'baseline':observe(lab,TOOLS_MOUNT)}
                path=out/'kwin-renderer.json'
                def persist():
                    path.write_text(json.dumps(evidence,sort_keys=True,indent=2)+'\n')
                    report['observations']['kwin-renderer']={'sha256':sha(path)};save()
                persist()
                node,reason=host_rendernode()
                evidence['accelerationPreflight']=reason;persist()
                lab.shutdown_guest(timeout=150);lab.verify_secondary('renderer-baseline')
                if node is not None and evidence['baseline'].get('verdict')=='SOFTWARE_LIKELY':
                    try:
                        lab.native_kwin_rendernode=node
                        lab.start('installed',online=False);ui.unlock_and_login();lab.enter_root_tty(installed=True)
                        phase(lab,'uefi-renderer-accelerated',fw,variant,'installed',['NATIVE_UEFI_LUKS2_BTRFS_GRUB_PASS','NATIVE_READONLY_STORE_INSTALL_WRITABLE_SECURE_CONFIG_PASS','NATIVE_ACTUAL_MANAGED_CATALOGUE_AND_STABLE_TRUST_PASS','NATIVE_OFFLINE_REAL_DESKTOP_AND_ORIGINAL_CHANNEL_TIMER_PASS'])
                        lab.gui();evidence['accelerated']=observe(lab,TOOLS_MOUNT);persist()
                        lab.shutdown_guest(timeout=150);lab.verify_secondary('renderer-accelerated')
                    except Exception as e:
                        evidence['accelerated']={'verdict':'INCOMPLETE','reason':type(e).__name__};persist()
                        if lab.proc is not None:lab.stop(force=True)
                    finally:lab.native_kwin_rendernode=None
                elif node is not None:evidence['accelerationPreflight']='not-needed-baseline-not-software';persist()
                report['observations'][label+'-secondary-final']=dict(sha256=lab.verify_secondary('renderer-final'));save()
                continue
            qa=None
            if variant=='encrypted' and a.signed_sublab:
                import importlib.util
                spec=importlib.util.spec_from_file_location('prior_qa',gen/'run-rc4-qa.py')
                prior=importlib.util.module_from_spec(spec);spec.loader.exec_module(prior)
                qa=prior.QA(lab,ui,out/'brand-qa.json',source/'assets/avatars')
                appchecks={}
                def observe(name,fn):
                    detail=fn()
                    appchecks[name]={'status':'actual','detail':str(detail)[:500]}
                    (out/'native-app-checks.json').write_text(json.dumps(appchecks,sort_keys=True,indent=2)+'\n')
                if a.diagnostic_scope in ('full','gui'):
                    flatpak_spec=importlib.util.spec_from_file_location('flatpak_ui',h/'flatpak_ui.py')
                    flatpak_ui=importlib.util.module_from_spec(flatpak_spec);flatpak_spec.loader.exec_module(flatpak_ui)
                    observe('offline_flatpaks',lambda:flatpak_ui.offline_apps(qa))
                    observe('avatar_initial',qa.initial_avatar)
                    observe('avatar_native_selection',qa.avatar_selection)
                    if a.profile=='kde':
                        observe('panel_shortcuts',qa.panel)
                        # Independent animation runtime gate remains mandatory.
                        # If VM cannot verify the effect, retain explicit status
                        # and continue unrelated printing/signed transaction QA.
                        kwin_spec=importlib.util.spec_from_file_location('kwin_runtime',h/'kwin_runtime.py')
                        kwin=importlib.util.module_from_spec(kwin_spec);kwin_spec.loader.exec_module(kwin)
                        appchecks['animation_theme_runtime']=kwin.observe(qa)
                        (out/'native-app-checks.json').write_text(json.dumps(appchecks,sort_keys=True,indent=2)+'\n')
                        print('NATIVE_KWIN_ANIMATION_GATE',appchecks['animation_theme_runtime']['status'],flush=True)
                    else:
                        observe('panel_shortcuts',lambda:qa.app('desktop','RC3_XFCE_NATIVE_PANEL_DEFAULTS_PASS'))
                    observe('original_wallpaper_and_theme',lambda:lab.run_guest(f'bash {TOOLS_MOUNT}/brand-runtime.sh {a.profile} defaults',marker='NATIVE_BRANDING_DEFAULT_ACTIVE_ORIGINAL_PAIR_THEME_PASS'))
                    observe('hp_native',qa.hp)
                    observe('office_pdf',lambda:qa.app('office','RC3_OFFICE_PDF_PASS'))
                    def scan():
                        qa.app('scanner','RC3_NATIVE_SANE_VIRTUAL_SCAN_PASS');lab.gui()
                        if a.profile=='kde':
                            # Actual Skanlite presents a chooser for the
                            # synthetic SANE test:0 / test:1 devices.
                            lab.wait_text(r'skanlite',timeout=90,tag='native-scanner-chooser-title')
                            lab.wait_text(r'dispositivos encontrados|found devices|devices found',timeout=45,tag='native-scanner-chooser')
                            lab.wait_text(r'frontend.tester',timeout=45,tag='native-scanner-synthetic-device')
                            lab.click_text(r'^test\s*:\s*0$',timeout=45,tag='native-scanner-test-zero')
                            lab.click_text(r'^aceptar$|^ok$',timeout=30,tag='native-scanner-confirm-test-zero')
                            lab.wait_text(r'vista previa|preview|escanear|digitalizar|scan',timeout=90,tag='native-scanner-entry')
                        else:
                            lab.wait_text(r'escan|scan',timeout=90,tag='native-scanner-entry')
                        qa.cleanup_app()
                    observe('scan_native',scan)
                    def thunderbird():
                        qa.app('start-thunderbird');lab.gui()
                        lab.wait_text(r'correo|cuenta|configura',timeout=120,tag='native-thunderbird-es')
                        qa.app('thunderbird-check','RC3_THUNDERBIRD_LANGPACK_ACTIVE_PASS');qa.cleanup_app()
                    observe('thunderbird_native',thunderbird)
                if a.diagnostic_scope in ('signed-core','signed-backend','gui-consent'):
                    # Actual account service change in the disposable account,
                    # independent of GUI gallery which is mandatory in GUI lane.
                    def core_avatar():
                        command="""u=$(id -u rc3test); runuser -u rc3test -- env HOME=/home/rc3test XDG_RUNTIME_DIR=/run/user/$u DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$u/bus busctl --system call org.freedesktop.Accounts "/org/freedesktop/Accounts/User$u" org.freedesktop.Accounts.User SetIconFile s "/run/current-system/sw/share/plasma/avatars/AyusOS Hacker.png" """
                        lab.run_guest(command)
                        import io
                        from PIL import Image,ImageChops,ImageStat
                        digest,data=qa.icon_data()
                        actual=Image.open(io.BytesIO(data)).convert('RGBA')
                        ref=Image.open(source/'assets/avatars/AyusOS Hacker.png').convert('RGBA').resize(actual.size,Image.Resampling.LANCZOS)
                        if min(actual.size)<200 or max(ImageStat.Stat(ImageChops.difference(actual,ref)).mean)>8:raise ValueError('core avatar bytes/pixels')
                        qa.avatar_sha=digest
                        qa.target('avatar-reregister');assert qa.icon_data()[0]==digest
                        return 'Actual synthetic account avatar selected via AccountsService and re-registration preserves source artwork'
                    try:observe('core_avatar_custom',core_avatar)
                    except Exception as e:
                        if hasattr(qa,'avatar_sha'):del qa.avatar_sha
                        appchecks['core_avatar_custom']={'status':'failed','detail':str(e)[:500]}
                        (out/'native-app-checks.json').write_text(json.dumps(appchecks,sort_keys=True,indent=2)+'\n')
                observe('custom_wallpaper',lambda:lab.run_guest(f'bash {TOOLS_MOUNT}/brand-runtime.sh {a.profile} customize',marker='NATIVE_CUSTOM_WALLPAPER_SET'))
                observe('custom_desktop_preferences',lambda:qa.app('desktop-customize','RC3_SYNTHETIC_USER_DESKTOP_PREFERENCES_SET'))
                report['observations']['actual-brand-apps-and-customization']={'status':'NATIVE_OBSERVED_SUBDIAGNOSTIC','sha256':sha(out/'native-app-checks.json')};save()
            lab.shutdown_guest(timeout=150);report['observations'][label+'-secondary-final']=dict(sha256=lab.verify_secondary('final'));save()
            if variant=='plain':
                assert lab.proc is None
                for disk in (lab.main,lab.backup):
                    assert disk.parent==lab.work and disk.is_file() and not disk.is_symlink()
                    disk.unlink()
            if variant=='encrypted' and a.signed_sublab:
                import importlib.util
                spec=importlib.util.spec_from_file_location('signed_sublab',h/'run-signed-native.py')
                module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
                if a.diagnostic_scope in ('signed-core','signed-backend','gui-consent','gui','lan'):
                    # V9 both hosted runners were terminated ~90s following
                    # the TAP/namespace boot. Signed localhost uses ordinary
                    # QEMU NAT only, no host network mutation or simulator.
                    if getattr(lab,'native_network_tap',False):raise ValueError('scoped diagnostic must not attach TAP')
                    report['observations']['separate-lan-proof']={'status':'pending-not-run-in-localhost-core'};save()
                    module.native(lab,ui,out/'synthetic-signed',qa=qa,network=None,scope=a.diagnostic_scope)
                else:
                    network=h/'network-lab.sh'
                    try:
                        startup=subprocess.run(['bash',str(network),'start'],check=True,capture_output=True,text=True,timeout=430)
                        (out/'network-server-ready.txt').write_text(startup.stdout)
                        lab.native_network_tap=True
                        module.native(lab,ui,out/'synthetic-signed',qa=qa,network=network,scope=a.diagnostic_scope)
                    finally:
                        subprocess.run(['bash',str(network),'cleanup'],check=True,timeout=90)
                report['observations']['signed-sublab']=dict(sha256=sha(out/'synthetic-signed/signed-sublab.json'));save()
        except BaseException as e:report['failure']=str(e)[:800];save();raise
        finally:
            if lab.proc is not None:lab.stop(force=True)
    assert sha(iso)==a.artifact_sha
    if a.diagnostic_scope!='full':
        # Only partial scoped report. Aggregate is a distinct reviewed
        # operation using exact independently retrieved evidence artifacts.
        report['status']='SCOPED_NATIVE_COMPLETED_NOT_RELEASE'
        save()
        print('SCOPED_NATIVE_COMPLETED_NOT_RELEASE',a.diagnostic_scope,a.profile,a.artifact_sha)
        return
    if a.full_gate:
        import importlib.util
        spec=importlib.util.spec_from_file_location('report',h/'native-report.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        module.finish(out,a.profile,a.identity,remote_source_commit,a.artifact_sha,a.lock_sha)
    else:print('ACTUAL_BASELINE_COMPLETE_NOT_FULL_GATE')
if __name__=='__main__':main()
