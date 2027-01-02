"""Actual signed localhost GUI/boot transaction sublab, NOT a full release gate.
Imports existing Lab/Calamares in disposable hosted runner only.
"""
import hashlib,json,re,subprocess,time
from pathlib import Path
from rc3_vm import TOOLS_MOUNT,PASSWORD,norm

R='/var/lib/ayusos/stable-native-lab'
N='/var/lib/ayusos/update-notice-stable-987.0-STABLE.json'
# Same installed native Python/OpenSSL closure as prior reviewed VM driver.
RUNNER=r"""paths=$(nix-store -qR /run/current-system); p=$(printf '%s\n' "$paths" | grep -E '/[^/]+-python3-[0-9]+\.[0-9]+\.[0-9]+$' | while read -r p; do if test -x "$p/bin/python3"; then echo "$p/bin/python3"; break; fi; done); o=$(printf '%s\n' "$paths" | grep -E '/[^/]+-openssl-[0-9].*-bin$|/[^/]+-openssl-[0-9]+\.[0-9]+\.[0-9]+[a-z]?$' | while read -r p; do if test -x "$p/bin/openssl"; then echo "$p/bin"; break; fi; done); test -x "$p"; test -x "$o/openssl"; export PATH="$o:/run/current-system/sw/bin:/run/wrappers/bin:/run/current-system/sw/sbin"; """
def exact_managed_state(observed,states,source_seq,boot_seq,selected_seq,paths_sha):
    # Compare independently observed source/package/pin bytes against signed
    # synthetic feed state and separately validate both closure catalogues.
    assert observed['sourcePathsSha256']==paths_sha
    for name in ('nixpkgsSha256','managedSha256','sourceSha256'):
        assert observed[name]==states[source_seq][name],('working state mismatch',name,source_seq)
    assert observed['bootedCatalogueSha256']==states[boot_seq]['sourceSha256'],('booted catalogue mismatch',boot_seq)
    assert observed['selectedCatalogueSha256']==states[selected_seq]['sourceSha256'],('selected catalogue mismatch',selected_seq)

def native(lab,ui,out,qa=None,network=None,scope='full'):
    if scope not in ('full','signed-core','signed-backend','gui-consent','gui','lan'):raise ValueError('invalid native scope')
    out=Path(out);out.mkdir(exist_ok=False);stage={};observations=[]
    def save(): (out/'signed-sublab.json').write_text(json.dumps(dict(status='SYNTHETIC_LAB_NOT_RELEASE',scope=scope,gates=stage,observations=observations),indent=2)+'\n')
    save()
    def phase(name,marker=None,timeout=300):
        text=lab.run_guest(RUNNER+f'"$p" {TOOLS_MOUNT}/signed-lab.py {name}',marker=marker,timeout=timeout)
        (out/(name+'.txt')).write_text(text);observations.append(dict(kind='phase',name=name,guestExit=lab.last_guest_rc,observedSha256=hashlib.sha256(text.encode()).hexdigest()));save();return text
    def cmd(c,timeout=180,check=True):
        t=lab.run_guest(c,timeout=timeout,check=check)
        observations.append(dict(kind='guest-command',commandSha256=hashlib.sha256(c.encode()).hexdigest(),guestExit=lab.last_guest_rc,observedSha256=hashlib.sha256(t.encode()).hexdigest()));save()
        return t
    def boot():lab.start('installed',online=True);ui.unlock_and_login();lab.enter_root_tty(installed=True);lab.gui()
    def network_observe():
        if qa is None or (scope!='lan' and network is None):raise RuntimeError('installed network sublab missing')
        def net(*args,timeout=60):
            if scope=='lan':
                if network is not None or getattr(lab,'native_network_tap',False):raise ValueError('LAN must be wholly guest-local')
                return cmd(f'bash {TOOLS_MOUNT}/guest-lan.sh {lab.desktop} '+ ' '.join(args),timeout=timeout)
            return subprocess.check_output(['bash',str(network),*args],text=True,timeout=timeout)
        if scope in ('full','signed-core','signed-backend','lan'):
            uuid=net('uuid').strip()
            assert re.fullmatch(r'[0-9a-fA-F-]{36}',uuid)
            text=cmd(f'bash {TOOLS_MOUNT}/network-guest.sh {lab.desktop} discover {uuid}',timeout=800)
            assert 'NATIVE_INSTALLED_DUAL_STACK_DISCOVERY_AND_TWO_LOCAL_COMPLETED_PRINTS_PASS' in text
            remote=net('verify-printed',timeout=250)
            assert 'NATIVE_ACTUAL_REMOTE_TWO_PRINT_JOBS_COMPLETED_PASS' in remote
            (out/'native-printer-remote.txt').write_text(text+remote)
            cmd(f'bash {TOOLS_MOUNT}/network-guest.sh {lab.desktop} cleanup')
            stage['actual_installed_network_print']='actual';save()
        else:
            cmd(f'bash {TOOLS_MOUNT}/network-guest.sh {lab.desktop} setup-only')
        if scope in ('full','gui','lan'):
            # Real graphical authenticated SMB share and byte-exact copy.
            qa.app('smb-start');lab.gui()
            if lab.desktop=='xfce':
                lab.wait_text(r'autenticacion requerida|introduzca la contrasena|password',timeout=50,tag='native-smb-auth')
                lab.key('ctrl-a');lab.type_text('WORKGROUP');lab.key('tab');lab.type_text('rc3-share-only');lab.key('ret')
            lab.wait_text(r'rc3.?smb',timeout=100,tag='native-smb-share')
            lab.key('esc');lab.key('ctrl-a');lab.key('ctrl-c');lab.key('ctrl-l');lab.type_text('/home/rc3test');lab.key('ret')
            time.sleep(3);lab.key('esc');lab.key('ctrl-v');time.sleep(3)
            lab.screen('native-smb-copy')
            text=qa.app('smb-check','RC3_AUTHENTICATED_SMB_COPY_SHA256_PASS')
            (out/'native-smb.txt').write_text(text);qa.cleanup_app()
            stage['actual_installed_authenticated_smb']='actual';save()
        if scope=='gui':
            lab.native_network_tap=False
            return
        inbound=net('inbound',timeout=30)
        assert 'NATIVE_ISOLATED_REMOTE_CLIENT_CANNOT_REACH_CUPS_SMB_SERVERS' in inbound
        net('stop-services',timeout=30)
        counters={}
        def count(family):
            t=cmd(f'bash {TOOLS_MOUNT}/network-guest.sh {lab.desktop} counters {family}')
            m=re.search(r'^NATIVE_FW_COUNTER=(\d+),(\d+)$',t,re.M)
            if not m:raise RuntimeError('missing actual firewall counters')
            return tuple(map(int,m.groups()))
        for family in (4,6):
            before=count(family)
            net('packet',str(family),'64',timeout=30);time.sleep(2)
            bad=count(family)
            assert bad[0]==before[0] and bad[1]>=before[1]+3,(family,before,bad)
            net('packet',str(family),'255',timeout=30);time.sleep(2)
            good=count(family)
            assert good[0]>=bad[0]+3,(family,bad,good)
            counters[str(family)]={'before':before,'badTTL':bad,'goodTTL':good}
        (out/'native-firewall.json').write_text(json.dumps(counters,sort_keys=True)+'\n')
        stage['actual_installed_inbound_closed_link_scoped_firewall']='actual';save()
        # No TAP on the next boot. Existing queue must still survive each
        # genuine update generation (the server remains isolated until cleanup).
        lab.native_network_tap=False
        if scope=='full':stage['actual_installed_network_print_and_smb']='actual';save()
    def preserve_desktop():
        if qa is not None:
            if scope in ('full','gui') or hasattr(qa,'avatar_sha'):
                qa.avatar_persist()
                stage['native_avatar_preserved_after_boot']='actual';save()
            qa.app('desktop-persist','RC3_DESKTOP_USER_PREFERENCES_PERSIST_PASS')
            cmd(f'bash {TOOLS_MOUNT}/brand-runtime.sh {lab.desktop} preserve',timeout=90)
            stage['native_desktop_wallpaper_preserved_after_boot']='actual';save()
            lab.gui();lab.screen('native-synthetic-brand-preserved')
        if stage.get('actual_installed_network_print')=='actual':
            text=cmd(f'bash {TOOLS_MOUNT}/network-guest.sh {lab.desktop} preserve')
            assert 'NATIVE_EXISTING_PRINTER_QUEUE_AND_LOCAL_FIREWALL_PRESERVED' in text
            stage['native_existing_printer_queue_preserved_after_boot']='actual';save()
    def reboot():lab.shutdown_guest(timeout=150);boot();preserve_desktop()
    def serve(mode='serve'):
        assert mode in ('serve','serve-truncated','serve-untrusted')
        cmd(RUNNER+f'systemd-run --quiet --unit=ayusos-synthetic-https --collect --property=Type=simple --setenv=PATH="$PATH" "$p" {TOOLS_MOUNT}/signed-lab.py {mode}')
        for _ in range(10):
            cmd('systemctl is-active --quiet ayusos-synthetic-https.service && ss -H -ltn | grep -q "127.0.0.1:18443"',check=False)
            if lab.last_guest_rc==0:return
            time.sleep(2)
        raise RuntimeError('No actual localhost TLS listener')
    def read_json(c):
        outtext=cmd(c)
        candidates=[line for line in outtext.splitlines() if line.startswith('{') and line.endswith('}')]
        if len(candidates)!=1:raise RuntimeError('Expected machine-readable guest JSON')
        return json.loads(candidates[0])
    def fact():return read_json(RUNNER+f'"$p" {TOOLS_MOUNT}/signed-lab.py facts')
    def notice():return read_json('cat '+N)
    def unchanged(a,b):
        if a!=b:raise RuntimeError('Unexpected machine mutation')
    def check_only(expect,ok=True):
        text=cmd('systemctl start ayusos-stable-check.service',timeout=200,check=False)
        if (lab.last_guest_rc==0)!=ok:raise RuntimeError('unexpected actual check status '+text[-400:])
        n=notice()
        if n['status']!=expect:raise RuntimeError('Wrong notice '+repr(n))
        return n
    def wait_state(expect,timeout=2700):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            n=notice()
            if n['status']==expect:return n
            if n['status']=='error':raise RuntimeError('actual update errored')
            time.sleep(4)
        raise TimeoutError('No actual native status '+expect)
    def status_menu_click(label,tag):
        # Real installed menu desktop entry; launch through actual
        # active synthetic graphical user, not through a root updater.
        if qa is None:raise RuntimeError('actual native graphical QA required')
        # Verify the exact installed desktop entry, then execute its command
        # through the actual logged-in desktop launcher (not serial runuser).
        cmd(r'''
entry=$(readlink -f /run/current-system/sw/share/applications/ayusos-stable-update-status.desktop)
launcher=$(readlink -f /run/current-system/sw/bin/ayusos-stable-update-gui)
case "$entry" in /nix/store/*/share/applications/ayusos-stable-update-status.desktop) ;; *) exit 2;; esac
case "$launcher" in /nix/store/*/bin/ayusos-stable-update-gui) ;; *) exit 2;; esac
test -x "$launcher"
test -x /run/current-system/sw/bin/env
grep -Fxq "Exec=$launcher --status" "$entry"
grep -Fxq 'Name=AyusOS · Actualizaciones' "$entry"
''')
        # V31's actual Xfce capture showed ampersands instead of slash and
        # slash instead of hyphen: the installed graphical keymap is US,
        # not the Spanish physical mapping selected for the installer.
        # Save only this harmless command, before any authentication prompt.
        lab.gui()
        lab.key('alt-f2');time.sleep(2)
        # XFCE's app finder interprets a leading absolute path WITH arguments
        # as a single file URI (observed V32 error). Use a command name first.
        status_cmd=('env ' if lab.desktop=='xfce' else '')+'/run/current-system/sw/bin/ayusos-stable-update-gui --status'
        lab.type_text(status_cmd,layout='us')
        time.sleep(2)
        launch_text=lab.fulltext()
        launch_match='/run/current-system/sw/bin/ayusos-stable-update-gui--status' in re.sub(r'\s+','',launch_text)
        lab.screen('actual-status-command-verified' if launch_match else 'actual-status-command-unverified')
        print('NATIVE_DESKTOP_COMMAND_OCR_MATCH',launch_match,flush=True)
        lab.key('ret');time.sleep(3)
        print('NATIVE_STATUS_EXACT_DESKTOP_EXEC_LAUNCHED_VIA_GUI',flush=True)
        expected={'^preparar actualizacion$':'Preparar actualización',
                  '^confirmar arranque$':'Confirmar arranque',
                  '^comprobar ahora$':'Comprobar ahora'}[label]
        probe=RUNNER+r''' "$p" - <<'PYMENU'
import pathlib,pwd
uid=pwd.getpwnam('rc3test').pw_uid
found=[]
for p in pathlib.Path('/proc').iterdir():
    if not p.name.isdigit():continue
    try:
        if p.stat().st_uid!=uid:continue
        a=(p/'cmdline').read_bytes().split(b'\0')
        exe=str((p/'exe').resolve())
        if a and exe.startswith('/nix/store/') and pathlib.Path(exe).name in ('zenity','.zenity-wrapped') and b'--list' in a and '--column=Acción'.encode() in a and b'--hide-header' in a:
            found.append(a)
    except OSError:continue
assert len(found)==1
a=found[0]
assert b'--width=500' in a and b'--height=360' in a and EXPECTED in a
print('NATIVE_ACTUAL_ZENITY_LIST_ARGV_PASS')
PYMENU'''
        probe=probe.replace('EXPECTED',repr(expected.encode()))
        deadline=time.monotonic()+35
        while time.monotonic()<deadline:
            result=cmd(probe,timeout=25,check=False)
            if lab.last_guest_rc==0 and 'NATIVE_ACTUAL_ZENITY_LIST_ARGV_PASS' in result:break
            time.sleep(2)
        else:
            lab.fulltext('actual-status-menu-not-open')
            raise RuntimeError('Actual status list process absent or ambiguous')
        # Actual V17 XFCE list expands to x0..999, y0..360.
        # Require visible exact application heading and real row; do not
        # assume dialog centering or click its default action.
        region=(0,0,.85,.85)
        lab.wait_text(r'ayusos\s*[·.\-]?\s*actualizaciones',timeout=40,region=region,tag='actual-status-menu-title')
        lab.click_text(label,timeout=45,region=region,tag=tag)
        lab.click_text(r'^aceptar$|^ok$',timeout=35,region=region,tag='actual-status-menu-accept')
    def consent_cancel():
        lab.click_text(r'^mas tarde$|^later$',timeout=35,region=(.20,.20,.80,.85),tag='actual-consent-cancel')
    def xfce_auth(label,cancel):
        mode={'^preparar actualizacion$':'apply','^confirmar arranque$':'confirm'}[label]
        guard=Path(__file__).with_name('xfce-focus.py').read_text()
        probe=RUNNER+r"""
x=/nix/store/61yis2ssz66hfs3lkk5drff1byf5dx31-libx11-1.8.14
r=/nix/store/r82i7b43l0axrsqvvqh6knw51qb7fh49-libxres-1.2.3
for lib in "$x" "$r"; do grep -Fxq "$lib" <<< "$paths" || exit 4; done
"$p" -I -B - MODE NOTICE "$x/lib/libX11.so.6" "$r/lib/libXRes.so.1" <<'PYFOCUS'
""".replace('MODE NOTICE',mode+' '+N)+guard+'\nPYFOCUS'
        def focus():
            start=time.monotonic()
            report=cmd(probe,timeout=12,check=False)
            if time.monotonic()-start>3:return None
            match=re.fullmatch(r'XFCE_AUTH_FOCUS ([a-f0-9]{64})',report.strip())
            return match[1] if lab.last_guest_rc==0 and match else None
        end=time.monotonic()+45
        while time.monotonic()<end:
            token=focus()
            if token:break
            time.sleep(.5)
        else:raise TimeoutError('XFCE agent, request or X11 focus unverified')
        def require_same():
            if focus()!=token:raise RuntimeError('XFCE authentication focus changed')
        if cancel:
            require_same()
            lab.key('esc')
            cmd(RUNNER+r''' "$p" -I -B - <<'PYCANCEL'
import os,pathlib,pwd,time
uid=pwd.getpwnam('rc3test').pw_uid
for _ in range(40):
    found=0
    for p in pathlib.Path('/proc').iterdir():
        if not p.name.isdigit():continue
        try:
            if p.stat().st_uid!=uid or pathlib.Path(os.readlink(p/'exe')).name not in ('zenity','.zenity-wrapped'):continue
            a=(p/'cmdline').read_bytes().split(b'\0')
            if (b'--info' in a and '--title=AyusOS · Actualizaciones'.encode() in a and
                '--text=Autorización cancelada o no disponible. No se ha confirmado ningún cambio.'.encode() in a):found+=1
        except OSError:continue
    if found==1:break
    time.sleep(.25)
else:raise SystemExit('XFCE cancellation outcome unverified')
PYCANCEL''',timeout=20)
            close_info()
            return
        for char in PASSWORD:
            require_same()
            lab.type_text(char)
        require_same()
        lab.key('ret')
    def gui_action(label,confirm=True,auth_cancel=False):
        status_menu_click(label,'actual-status-menu-action')
        lab.wait_text(r'mas tarde|later',timeout=40,region=(.20,.20,.80,.85),tag='actual-default-cancel-consent')
        if not confirm:
            consent_cancel()
            return
        # The installed GUI hardcodes this path. Never supply a substitute.
        cmd("""p=/run/wrappers/bin/pkexec
if ! test -x "$p" || ! test -u "$p" || ! test "$(stat -Lc %u "$p")" = 0; then
  echo NATIVE_STATUS_PKEXEC_WRAPPER_UNAVAILABLE
  exit 1
fi""")
        lab.click_text(label,timeout=40,region=(.20,.20,.80,.85),tag='actual-explicit-confirm')
        # Establish actual route before input. A terminal agent, missing peer
        # or inactive display is a hard stop, not an authentication success.
        route=Path(__file__).with_name('auth-route.py').read_text()
        route_mode={'^preparar actualizacion$':'apply','^confirmar arranque$':'confirm'}[label]
        def route_observation():
            return cmd(RUNNER+' "$p" -I -B - '+route_mode+' '+N+' <<\'ROUTE\'\n'+route+'\nROUTE',timeout=20,check=False)
        def desktop_peer(report):
            lines=report.splitlines()
            return ('AUTH_COUNTS 1 1 1' in lines and
                    'AUTH_PEER DESKTOP_AGENT' in lines and 'AUTH_REQUEST_EXACT True' in lines and
                    any(x.startswith('AUTH_SESSION active=True vt_match=True ') for x in lines) and
                    not any(x.startswith('AUTH_OBSERVATION_FAILED') for x in lines))
        deadline=time.monotonic()+35
        while time.monotonic()<deadline:
            if desktop_peer(route_observation()):break
            time.sleep(2)
        else:raise RuntimeError('No verified graphical authentication route; no input')
        print('NATIVE_REAL_DESKTOP_AUTH_ROUTE',flush=True)
        if lab.desktop=='xfce':
            try:return xfce_auth(label,auth_cancel)
            except TimeoutError:
                guard=Path(__file__).with_name('xfce-focus.py').read_text()
                mode={'^preparar actualizacion$':'apply','^confirmar arranque$':'confirm'}[label]
                cmd(RUNNER+r"""
"$p" -I -B - MODE NOTICE /nix/store/61yis2ssz66hfs3lkk5drff1byf5dx31-libx11-1.8.14/lib/libX11.so.6 /nix/store/r82i7b43l0axrsqvvqh6knw51qb7fh49-libxres-1.2.3/lib/libXRes.so.1 diagnose <<'PYFOCUS'
""".replace('MODE NOTICE',mode+' '+N)+guard+'\nPYFOCUS',timeout=15,check=False)
                raise
        # KDE: require both the real desktop agent route and visible prompt.
        # The actual post-reboot KDE prompt can split the title and lose
        # its leading characters in OCR; require the observed suffix plus
        # the explanatory text and exact confirm operation, and both buttons.
        lab.wait_text(r'(?:se necesita|esita) autenticacion|authentication required|contrasena|password',timeout=60,tag='lab-real-polkit')
        lab.wait_text(r'authentication is needed to run|se necesita autenticacion para ejecutar',timeout=30)
        if route_mode=='confirm':
            lab.wait_text(r'confirm[-–— ]booted',timeout=30)
        lab.wait_text(r'\baceptar$|\bok$',timeout=30,region=(.15,.1,.85,.85))
        lab.wait_text(r'\bcancelar$|\bcancel$',timeout=30,region=(.15,.1,.85,.85))
        if not desktop_peer(route_observation()):
            raise RuntimeError('Graphical authentication route changed; no input')
        if auth_cancel:
            lab.click_text(r'\bcancelar$|\bcancel$',timeout=30,region=(.15,.1,.85,.85),tag='actual-polkit-cancel')
            close_info();return
        lab.type_text(PASSWORD);lab.key('ret')
    def close_info():
        lab.wait_text(r'aceptar|ok|cerrar|close',timeout=60,tag='actual-result-info')
        lab.click_text(r'^(aceptar|ok|cerrar|close)$',timeout=30)
    def select_prior(name):
        # Actual GRUB generation selection via Nix, then voluntary reboot.
        assert re.fullmatch(r'system-[0-9]+-link',name)
        gen=name.split('-')[1]
        cmd(f'nix-env --profile /nix/var/nix/profiles/system --switch-generation {gen}; p=$(realpath /nix/var/nix/profiles/system); "$p/bin/switch-to-configuration" boot',timeout=600)
    def test_cleanup():
        # Actual cleanup service should SKIP due protected journal and roots.
        # A newly added unrooted store file detects an unintended real GC.
        cmd('echo synthetic-gc-guard > /tmp/ayusos-unrooted; p=$(nix-store --add /tmp/ayusos-unrooted); test -e "$p"; systemctl start ayusos-cleanup.service; test -e "$p"; test -s /var/lib/ayusos/stable-protected.json; test -L /nix/var/nix/gcroots/ayusos-stable-987.0-STABLE-previous; test -L /nix/var/nix/gcroots/ayusos-stable-987.0-STABLE-candidate',timeout=500)
    boot();preserve_desktop()
    if scope in ('signed-core','signed-backend','gui-consent'):
        if network is not None or getattr(lab,'native_network_tap',False):raise ValueError('signed core must remain localhost-only')
        # Separate mandatory future LAN proof. No claims of printer queue
        # persistence, discovery, authenticated SMB or link-scoped firewall
        # counters from this no-TAP run, even if signed transaction passes.
        for key in ('actual_installed_network_print','actual_installed_inbound_closed_link_scoped_firewall','native_existing_printer_queue_preserved_after_boot'):
            stage[key]='pending-separate-lan-proof'
        save()
    elif scope=='lan':
        if network is not None or getattr(lab,'native_network_tap',False):raise ValueError('LAN must not touch host network')
        try:
            cmd(f'bash {TOOLS_MOUNT}/guest-lan.sh {lab.desktop} start',timeout=430)
            network_observe()
        finally:
            text=cmd(f'bash {TOOLS_MOUNT}/guest-lan.sh {lab.desktop} cleanup',timeout=60)
            assert 'NATIVE_GUEST_LAN_FIXTURE_CLEANUP_PASS' in text
        stage['actual_guest_lan_fixture_cleanup']='actual';save()
    elif scope=='gui':
        if network is not None or getattr(lab,'native_network_tap',False):raise ValueError('GUI scope must remain no-TAP')
        stage['actual_installed_authenticated_smb']='pending-separate-lan-proof';save()
    else:
        network_observe()
    if qa is not None and scope in ('full','gui'):
        qa.bazaar_install();qa.bazaar_remove();qa.cleanup_app()
        stage['native_bazaar_gui_install_remove']='actual';save()
    if scope=='gui':
        lab.shutdown_guest(timeout=150)
        lab.verify_secondary('gui-final')
        stage['actual_final_secondary_disk_unchanged']='actual';save()
        print('NATIVE_GUI_SUBLAB_FINISHED_NOT_RELEASE')
        return
    prepared_fixture=phase('prepare','SYNTHETIC_DISTINCT_TRUST_GENERATION_PREPARED_NO_REBOOT',timeout=4000)
    assert 'NATIVE_SYNTHETIC_IDENTITY_EXACT_NIX_EVAL_PASS' in prepared_fixture
    reboot()
    gui_only=scope=='gui-consent'
    created=phase('create-feed-consent' if gui_only else 'create-feed-lan' if scope=='lan' else 'create-feed','SYNTHETIC_EXPIRED_EDGES_FRESH_SIGNED_INDEX_CREATED',timeout=1500)
    pin_available='NATIVE_EXACT_OFFICIAL_TEST_PIN_VERIFIED' in created
    if not pin_available:
        if gui_only:assert 'NATIVE_PIN_ONLY_NOT_IN_GUI_CONSENT_SCOPE' in created
        elif scope=='lan':assert 'NATIVE_PIN_ONLY_NOT_IN_LAN_SCOPE' in created
        else:
            assert 'NATIVE_PIN_ONLY_PENDING_OFFICIAL_METADATA_OR_PREFETCH_UNAVAILABLE' in created
            stage['actual_pin_only_official_next_generation']='pending-metadata-unavailable';save()
    serve()
    baseline=fact()
    expected_states=read_json(f'cat {R}/expected.json')['states']
    paths_sha=baseline['sourcePathsSha256']
    def exact(f,source_seq,boot_seq,selected_seq):
        exact_managed_state(f,expected_states,source_seq,boot_seq,selected_seq,paths_sha)
    exact(baseline,0,0,0)
    check_only('current');unchanged(baseline,fact())
    if scope=='lan':
        # One actual reviewed signed same-series edge on THIS guest, solely
        # to prove the existing discovered/manual test queue survives a
        # real prepared/booted/confirmed generation. Full core tests separate.
        phase('valid')
        n=check_only('available');assert n['sequence']==1 and n['manualAllowed'] is True
        digest=n['manifestSha256'];assert re.fullmatch(r'[0-9a-f]{64}',digest)
        cmd(f'test "$(ayusos-stable-update --apply {digest})" = prepared-for-boot',timeout=4000)
        prepared=fact();exact(prepared,1,0,1)
        assert prepared['bootId']==baseline['bootId'] and prepared['booted']==baseline['booted'] and prepared['profile']!=baseline['profile']
        reboot();serve()
        target=fact();exact(target,1,1,1)
        assert target['booted']==prepared['profile']==target['profile'] and target['bootId']!=baseline['bootId']
        check_only('confirm-needed')
        cmd('test "$(ayusos-stable-update --confirm-booted)" = applied; test ! -e /var/lib/ayusos/stable-protected.json')
        text=cmd(f'bash {TOOLS_MOUNT}/network-guest.sh {lab.desktop} preserve')
        assert 'NATIVE_EXISTING_PRINTER_QUEUE_AND_LOCAL_FIREWALL_PRESERVED' in text
        stage['actual_existing_printer_queue_preserved_after_signed_boot']='actual';save()
        cmd(f'rm -f {R}/sign.pem {R}/tls-private.pem {R}/untrusted-private.pem')
        lab.shutdown_guest(timeout=150);lab.verify_secondary('lan-final')
        stage['actual_final_secondary_disk_unchanged']='actual';save()
        print('NATIVE_GUEST_LAN_SAME_SIGNED_GENERATION_QUEUE_PROOF_NOT_RELEASE')
        return
    if not gui_only:
        cmd('test "$(nix eval --raw --no-write-lock-file path:/etc/nixos#nixosConfigurations.ayusos.config.system.stateVersion)" = 26.11',timeout=600)
        phase('legacy-refusal','NATIVE_EXPLICIT_RC4_NOT_A_SUPPORTED_STABLE_MIGRATION')
        stage['explicit_no_rc4_automatic_migration']='actual';save()
        cmd('flock /var/lib/ayusos/maintenance.lock -c "if ayusos-stable-update --check-only; then exit 1; fi"')
        unchanged(baseline,fact());stage['actual_maintenance_lock_refuses_check']='actual';save()
        for bad in ('expired','tamper'):
            phase(bad);check_only('error',ok=False);unchanged(baseline,fact())
        if scope=='signed-backend':stage['actual_signature_expiry_tamper_no_mutation']='actual';save()
        phase('valid')
        # Genuine transport negative checks with exact valid signed data:
        # refused connection, untrusted peer certificate, truncated HTTP body.
        cmd('systemctl stop ayusos-synthetic-https.service');check_only('error',ok=False);unchanged(baseline,fact())
        for bad_transport in ('serve-untrusted','serve-truncated'):
            serve(bad_transport);check_only('error',ok=False);unchanged(baseline,fact())
            cmd('systemctl stop ayusos-synthetic-https.service')
        serve();n=check_only('available');assert n['sequence']==1 and n['manualAllowed'] is True
        phase('initial');check_only('error',ok=False);unchanged(baseline,fact())
        phase('valid');n=check_only('available');assert n['sequence']==1 and n['manualAllowed'] is True
        stage['actual_signed_index_replay_refused']='actual';save()
        stage['actual_transport_refused_untrusted_tls_truncated_no_mutation']='actual';save()
        digest=n['manifestSha256'];assert re.fullmatch(r'[0-9a-f]{64}',digest)
        text=cmd(f'bash {TOOLS_MOUNT}/power-test.sh {lab.desktop} {digest}',timeout=600)
        assert 'NATIVE_ACTUAL_UNAVAILABLE_POWER_DETECTION_REFUSED_APPLY' in text
        assert notice()['status']=='available' and notice()['reason']=='power' and notice()['manualAllowed'] is False
        unchanged(baseline,fact())
        stage['actual_unavailable_power_detector_no_mutation']='actual'
        if 'NATIVE_ACTUAL_VIRTUAL_BATTERY_DISCHARGING_REFUSED_APPLY' in text:
            stage['actual_virtual_battery_discharging']='actual'
        else:
            assert 'NATIVE_VIRTUAL_BATTERY_MODULE_UNAVAILABLE_PENDING' in text
            stage['actual_virtual_battery_discharging']='pending-kernel-module'
            # Desktop kernels may not ship test_power. Fallback is real Linux
            # ACPI battery on the SAME installed guest, not a mocked predicate.
            table=out/'native-battery.aml'
            compile_result=subprocess.run(['iasl','-ve','-p',str(table.with_suffix('')),str(Path(__file__).with_name('native-battery.asl'))],capture_output=True,text=True,timeout=60)
            if compile_result.returncode==0 and table.is_file():
                lab.native_battery_table=table
                reboot();serve()
                actual=fact()
                assert all(actual[k]==baseline[k] for k in baseline if k!='bootId') and actual['bootId']!=baseline['bootId']
                text2=cmd(f'bash {TOOLS_MOUNT}/power-test.sh {lab.desktop} {digest} acpi',timeout=400,check=False)
                text+=text2
                if lab.last_guest_rc==0:
                    assert 'NATIVE_ACTUAL_ACPI_VIRTUAL_BATTERY_DISCHARGING_REFUSED_APPLY' in text2
                    n=notice();assert n['status']=='available' and n['reason']=='power' and n['manualAllowed'] is False
                    unchanged(actual,fact())
                    stage['actual_virtual_battery_discharging']='actual'
                else:
                    assert lab.last_guest_rc==4 and 'NATIVE_ACPI_BATTERY_NOT_DETECTED_PENDING' in text2
                    stage['actual_virtual_battery_discharging']='pending-actual-acpi-not-detected'
                lab.native_battery_table=None
                reboot();serve()
                normal=fact()
                assert all(normal[k]==baseline[k] for k in baseline if k!='bootId') and normal['bootId']!=actual['bootId']
                cmd('systemd-ac-power')
                baseline=normal
            else:
                stage['actual_virtual_battery_discharging']='pending-acpi-fixture-compile'
        (out/'native-power.txt').write_text(text);save()
    backend=scope=='signed-backend'
    if backend:
        # Separate backend lab explicitly does NOT prove notification, GUI
        # consent or PolKit. Actual root coordinator only in disposable VM.
        n=check_only('available');assert n['sequence']==1 and n['manualAllowed'] is True
        digest=n['manifestSha256'];assert re.fullmatch(r'[0-9a-f]{64}',digest)
        unchanged(baseline,fact())
        cmd(f'test "$(ayusos-stable-update --apply {digest})" = prepared-for-boot',timeout=4000)
        wait_state('prepared-for-boot')
    else:
        # Let real watcher observe power-denied status before restoring availability.
        if not gui_only:time.sleep(40)
        # Real stable watcher emits one availability notification; capture on
        # actual session bus, never forge Notification ActionInvoked.
        cmd("""u=$(id -u rc3test); systemd-run --quiet --collect --unit=ayusos-native-observe --uid=rc3test --setenv=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$u/bus --property=StandardOutput=file:/tmp/ayusos-native-notify.log $(command -v dbus-monitor) --session "type='method_call',interface='org.freedesktop.Notifications',member='Notify'" """)

        if gui_only:phase('valid')
        n=check_only('available');assert n['sequence']==1 and n['manualAllowed'] is True
        time.sleep(35)
        screen=lab.screen('native-update-availability-notification')
        # Actual V13 Xfce screenshot shows notification at x842..1264,
        # button x957..1100/y121..149, 1280x800. Scoped OCR, then real click.
        hits=[]
        # KDE notification can be mid-right (V17 x912..1244,y403..539).
        region=(.65,0,1,.95)
        if lab.find_text(r'actualizacion disponible|update available',screen,region) and lab.find_text(r'validada disponible|validated update',screen,region):
            hits.extend(lab.find_text(r'^preparar actualizacion$',screen,region))
        # Xfce-only fallback: the exact V13 screenshot visibly contains the
        # full button label, but sparse OCR omitted its initial P. Require the
        # same geometry and independent title/body anchors in the actual frame.
        if not hits and lab.desktop=='xfce' and screen.size==(1280,800):
            title=lab.find_text(r'^actualizacion disponible$',screen,(.70,.015,.97,.075))
            body=lab.find_text(r'validada disponible',screen,(.70,.055,.985,.115))
            clipped=lab.find_text(r'^reparar$|^preparar$',screen,(957/1280,121/800,1100/1280,149/800))
            if title and body and clipped:
                hits=clipped
        if hits:
            lab.click(*hits[0].center)
            lab.wait_text(r'mas tarde|later',timeout=40,region=(.20,.20,.80,.85),tag='actual-notification-opens-consent')
            consent_cancel()
            stage['actual_notification_action_consent']='actual'
        else:
            stage['actual_notification_action_consent']='pending-no-visible-action'
            gui_action(r'^preparar actualizacion$',False)
        time.sleep(3);unchanged(baseline,fact())
        checked=notice()['checkedAt']
        # Actual native status menu Check button invokes fixed check-only service.
        status_menu_click(r'^comprobar ahora$','actual-manual-check-menu')
        close_info()
        assert notice()['checkedAt']>=checked and notice()['status']=='available'
        unchanged(baseline,fact());stage['actual_manual_check_menu']='actual';save()
        time.sleep(40)
        cmd("""test $(grep -c 'string "Preparar actualización"' /tmp/ayusos-native-notify.log) -eq 1""")
        stage['actual_gui_notification_dedup' if gui_only else 'signature_expiry_tamper_notification_dedup']='actual';save()
        gui_action(r'^preparar actualizacion$',False);time.sleep(3);unchanged(baseline,fact())
        stage['real_gui_cancel_no_mutation']='actual';save()
        gui_action(r'^preparar actualizacion$',True,auth_cancel=True);time.sleep(3);unchanged(baseline,fact())
        stage['real_polkit_cancel_no_mutation']='actual';save()
        gui_action(r'^preparar actualizacion$',True);wait_state('prepared-for-boot');close_info()
    prepared=fact();exact(prepared,1,0,1);assert prepared['bootId']==baseline['bootId'] and prepared['booted']==baseline['booted'] and prepared['profile']!=baseline['profile']
    cmd('grep -qx AnimationDuration=120 /etc/nixos/ayusos/config/kwinrc; test ! -x /run/current-system/sw/bin/tree')
    test_cleanup();stage['actual_backend_apply_no_forced_reboot_protected_gc' if backend else 'real_gui_accept_no_forced_reboot_protected_gc']='actual';save()
    reboot();serve()
    first=fact();exact(first,1,1,1);assert first['booted']==prepared['profile']==first['profile'] and first['bootId']!=baseline['bootId']
    check_only('confirm-needed')
    if backend:
        cmd('test "$(ayusos-stable-update --confirm-booted)" = applied')
        wait_state('applied');stage['actual_backend_confirm_booted']='actual';save()
    else:
        gui_action(r'^confirmar arranque$',True);wait_state('applied');close_info()
        if gui_only:stage['actual_gui_confirm_booted']='actual';save()
    cmd('test ! -e /var/lib/ayusos/stable-protected.json; test ! -L /nix/var/nix/gcroots/ayusos-stable-987.0-STABLE-previous; test ! -L /nix/var/nix/gcroots/ayusos-stable-987.0-STABLE-candidate')
    if gui_only:
        # One real GUI-authorized update only. Backend owns later edge,
        # power, signature negatives and rollback. Ensure no further
        # generation prepared, no automatic second apply.
        n=check_only('available');assert n['sequence']==2 and n['manualAllowed'] is True
        unchanged(first,fact())
        stage['actual_gui_first_exact_source_transition']='actual';save()
        phase('facts')
        cmd('test "$(nix eval --raw --no-write-lock-file path:/etc/nixos#nixosConfigurations.ayusos.config.system.stateVersion)" = 26.11',timeout=600)
        stage['actual_stateVersion_preserved']='actual';save()
        cmd(f'rm -f {R}/sign.pem {R}/tls-private.pem {R}/untrusted-private.pem')
        lab.shutdown_guest(timeout=150);lab.verify_secondary('gui-consent-final')
        stage['actual_final_secondary_disk_unchanged']='actual';save()
        print('NATIVE_GUI_CONSENT_FIRST_SIGNED_GENERATION_ONLY_NOT_RELEASE')
        return
    # Same fresh index retained historical next edge, never skipped.
    n=check_only('available');assert n['sequence']==2 and n['manualAllowed'] is True
    # Second edge is explicit synthetic lab request with controlled fault.
    # GUI consent was independently performed on the first edge.
    text=cmd(RUNNER+f'"$p" {TOOLS_MOUNT}/signed-lab.py interrupt',timeout=4000,check=False)
    assert lab.last_guest_rc==73 and 'SYNTHETIC_ACTUAL_PROCESS_CUT_AFTER_DURABLE_COMMIT' in text
    second_before=fact();exact(second_before,2,1,2);assert second_before['bootId']==first['bootId'] and second_before['booted']==first['booted'] and second_before['profile']!=first['profile']
    cmd('systemctl start ayusos-stable-update-recover.service',timeout=400)
    wait_state('prepared-for-boot')
    second=fact();assert second==second_before
    stage['actual_interrupted_commit_native_recovery']='actual';save()
    test_cleanup()
    reboot();serve()
    target=fact();exact(target,2,2,2);assert target['booted']==second['profile']==target['profile']
    rollback_base=first; seq=2
    if pin_available:
        # Second edge is actual official 26.11 pin-only native update.
        expected='32495c760d5d963a175b0048d9447612acc3574f'
        assert target['pinRev']==expected and target['lock']!=first['lock']
        cmd('test ! -x /run/current-system/sw/bin/tree; grep -qx FilterBar=false /etc/nixos/ayusos/config/dolphinrc; grep -qx AnimationDuration=120 /etc/nixos/ayusos/config/kwinrc')
        # Actual Nix-evaluated toplevel from authorized local lock and native
        # running generation must agree; verify actual source revision too.
        meta=read_json(f'cat {R}/exact-upstream-pin.json')
        store=meta['storePath'];assert meta['pin']['rev']==expected and re.fullmatch(r'/nix/store/[0-9a-df-np-sv-z]{32}-source',store)
        cmd(f'test "$(nix eval --raw --no-write-lock-file --apply \'x: toString x\' path:/etc/nixos#nixosConfigurations.ayusos.pkgs.path)" = {store}; test "$(nix eval --raw --no-write-lock-file path:/etc/nixos#nixosConfigurations.ayusos.config.system.build.toplevel.outPath)" = "$(realpath /run/booted-system)"',timeout=600)
        # Native revision text may be unavailable in NixOS test profiles;
        # actual pinned source path/NAR and exact booted toplevel are the
        # authoritative proof. Record real metadata without inventing it.
        revision=cmd('nixos-version --json',timeout=30)
        (out/'native-upstream-runtime.txt').write_text(revision)
        check_only('confirm-needed');cmd('test "$(ayusos-stable-update --confirm-booted)" = applied; test ! -e /var/lib/ayusos/stable-protected.json')
        rollback_base=fact()
        stage['actual_pin_only_official_next_generation']='actual';save()
        # Third edge changes curated package and allowed declarative file,
        # retaining exact now-confirmed newer lock.
        n=check_only('available');assert n['sequence']==3 and n['manualAllowed'] is True
        digest=n['manifestSha256'];assert re.fullmatch(r'[0-9a-f]{64}',digest)
        cmd(f'test "$(ayusos-stable-update --apply {digest})" = prepared-for-boot',timeout=4000)
        third=fact();exact(third,3,2,3);assert third['bootId']==rollback_base['bootId'] and third['booted']==rollback_base['booted'] and third['profile']!=rollback_base['profile'] and third['lock']==rollback_base['lock']
        test_cleanup();reboot();serve();target=fact();exact(target,3,3,3);assert target['booted']==third['profile']==target['profile']
        seq=3
    stage['missed_expired_edges_forward_voluntary_boot']='actual';save()
    cmd('test -x /run/current-system/sw/bin/tree; grep -qx FilterBar=true /etc/nixos/ayusos/config/dolphinrc')
    # Deliberately boot old before confirming mixed edge, retain both roots.
    select_prior(rollback_base['generation']);reboot();serve()
    rollback=fact();exact(rollback,seq,seq-1,seq-1);assert rollback['booted']==rollback_base['booted']==rollback['profile']
    check_only('rollback-held')
    # Deliberate explicit source restoration, not check-only nor automatic
    # recovery. Require actual prior boot, exact CLI token and retained roots.
    cmd('test "$(ayusos-stable-update --restore-rollback)" = rollback-held',timeout=300)
    cmd(f'grep -qx FilterBar=false /etc/nixos/ayusos/config/dolphinrc; grep -qx AnimationDuration=120 /etc/nixos/ayusos/config/kwinrc; grep -Fqx "[]" /etc/nixos/ayusos/config/managed-packages.json; test ! -e /run/current-system/sw/bin/tree; grep -qx {seq} /var/lib/ayusos/update-sequence-stable-987.0-STABLE')
    restored=fact();exact(restored,seq-1,seq-1,seq-1)
    check_only('rollback-held');unchanged(restored,fact());test_cleanup()
    stage['actual_exact_managed_source_state_transitions']='actual';save()
    stage['real_old_boot_mixed_source_and_packages_restored_anti_replay']='actual';save()
    phase('facts')
    cmd('test "$(nix eval --raw --no-write-lock-file path:/etc/nixos#nixosConfigurations.ayusos.config.system.stateVersion)" = 26.11',timeout=600)
    stage['actual_stateVersion_preserved']='actual';save()
    cmd(f'rm -f {R}/sign.pem {R}/tls-private.pem {R}/untrusted-private.pem');lab.shutdown_guest(timeout=150)
    lab.verify_secondary('synthetic-final')
    stage['actual_final_secondary_disk_unchanged']='actual';save()
    print('SIGNED_SYNTHETIC_SUBLAB_ONLY_PASS')
