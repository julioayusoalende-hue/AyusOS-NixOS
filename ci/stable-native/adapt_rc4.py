"""Generate narrow stable lab harness from immutable RC4 native-tested inputs."""
import hashlib,re,sys
from pathlib import Path
PINS={'rc3_vm.py':'2d590a141beba4c3054739b24517c085d9bbbc15',
'test_harness.py':'126f95069ce89edd5cc1e67e5452a45498a7c5ff',
'run-rc4-qa.py':'840aa2edc2d3cef16bb42dd71fdbf7737101c51c',
'guest-tools/qa-agent.sh':'76db4a075a868445d0c4fcf834d9cbf2c43de506',
'guest-tools/rc4-targeted.sh':'3cf488bf1958991b153f9dda44cee57e5afeb630',
'guest-tools/apps/rc3_apps.sh':'18b40a8f3b75cebc94ec56a9b80bcac1f09f09bb',
'guest-tools/guest-validate.sh':'e6bd0d76363bc26c8caddae2ff388dbc383886a1'}
def blob_sha(raw):return hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()
def one(text,old,new):
    if text.count(old)!=1:raise ValueError('prior harness drift: '+old[:60])
    return text.replace(old,new,1)
def indent(text,start,end,condition):
    a=text.index(start);b=text.index(end,a)
    return text[:a]+condition+''.join('    '+line if line.strip() else line for line in text[a:b].splitlines(keepends=True))+text[b:]
def transform(text):
    text=one(text,"existing=False, allow_local_lab=False, layout='es'):", "existing=False, allow_local_lab=False, layout='es', firmware='uefi', encrypted=True):")
    # A prior guest shutdown may reset the hosted runner's device ACL.
    # Reuse the existing checked per-UID KVM probe before each new Lab.
    text=one(text,"        if not os.access('/dev/kvm', os.R_OK | os.W_OK):\n            raise RuntimeError('KVM unavailable or inaccessible; no slow fallback')\n","        check_kvm_access()\n")
    text=one(text,"        self.desktop = desktop\n","        if firmware not in ('bios','uefi'): raise ValueError('firmware')\n        self.firmware=firmware\n        self.encrypted=bool(encrypted)\n        if firmware=='bios' and self.encrypted:raise ValueError('BIOS installation unsupported')\n        self.desktop = desktop\n")
    text=one(text,'AyusOS-NixOS-RC4-DEVELOPMENT-{desktop}.iso','AyusOS-NixOS-1.0-STABLE-{desktop}.iso')
    text=one(text,"identity = dict(desktop=desktop, isoSha256=self.iso_sha, toolsSha256=self.tools_sha,","identity = dict(desktop=desktop, firmware=firmware, encrypted=self.encrypted, isoSha256=self.iso_sha, toolsSha256=self.tools_sha,")
    code="             '-drive',f'if=pflash,format=raw,unit=0,readonly=on,file={self.code}',\n             '-drive',f'if=pflash,format=raw,unit=1,file={self.vars}',\n"
    text=one(text,code,"             *(['-drive',f'if=pflash,format=raw,unit=0,readonly=on,file={self.code}',\n                '-drive',f'if=pflash,format=raw,unit=1,file={self.vars}'] if self.firmware=='uefi' else []),\n")
    marker="        cmd += ['-drive',f'file={self.tools_iso},media=cdrom,format=raw,readonly=on,if=ide,index=3']"
    text=one(text,marker,marker+"\n        if getattr(self,'native_network_tap',False):\n            if mode!='installed' or not online: raise ValueError('isolated TAP only during installed online test')\n            cmd += ['-netdev','tap,id=aynet,ifname=aynat-tap,script=no,downscript=no','-device','virtio-net-pci,id=aynic,netdev=aynet,mac=52:54:00:ab:cd:02']")
    text=one(text,"        self.proc=subprocess.Popen(cmd,stdout=qlog,stderr=subprocess.STDOUT,start_new_session=True)",
        "        if getattr(self,'native_battery_table',None):\n            table=Path(self.native_battery_table).resolve(strict=True)\n            if mode!='installed' or self.firmware!='uefi' or not table.is_file() or self.work.parent not in table.parents or table.name!='native-battery.aml': raise ValueError('invalid synthetic ACPI battery')\n            cmd += ['-acpitable',f'file={table}']\n        self.proc=subprocess.Popen(cmd,stdout=qlog,stderr=subprocess.STDOUT,start_new_session=True)")
    # Optional accelerated display is exclusively a diagnostic on an
    # already installed KDE guest; no host ACL/driver/settings changes.
    marker="        self.proc=subprocess.Popen(cmd,stdout=qlog,stderr=subprocess.STDOUT,start_new_session=True)"
    text=one(text,marker,'''        if getattr(self,'native_kwin_rendernode',None):
            node=Path(self.native_kwin_rendernode)
            if mode!='installed' or online or self.desktop!='kde' or not re.fullmatch(r'/dev/dri/renderD[0-9]+',str(node)) or node.resolve()!=node or not stat.S_ISCHR(node.stat().st_mode) or not os.access(node,os.R_OK|os.W_OK):raise ValueError('invalid native render node')
            if cmd.count('virtio-vga')!=1 or cmd.count('none')!=1:raise ValueError('unexpected render command')
            cmd[cmd.index('virtio-vga')]='virtio-vga-gl'
            cmd[cmd.index('none')]='egl-headless,rendernode='+str(node)
        self.proc=subprocess.Popen(cmd,stdout=qlog,stderr=subprocess.STDOUT,start_new_session=True)''')
    # Actual product installs UEFI only. Encryption optional on UEFI.
    text=indent(text,"        cipher=lab.wait_text(", "        self.next('partition-to-summary')","        if lab.encrypted:\n")
    text=indent(text,"        lab.wait_text(r'please enter passphrase", "        lab.wait_text(r'rc3test|rc3 test", "        if lab.encrypted:\n")
    text=one(text,"    def install(self):\n        lab=self.lab","    def install(self):\n        lab=self.lab\n        if lab.firmware!='uefi':raise ValueError('BIOS installer UI deliberately not invoked')")
    text=one(text,"        print('CALAMARES_CONFIRMED_VDA_LUKS_BTRFS',flush=True)","        print('CALAMARES_CONFIRMED_VDA_UEFI_LUKS2_BTRFS' if lab.encrypted else 'CALAMARES_CONFIRMED_VDA_UEFI_PLAIN_BTRFS',flush=True)")
    return text

def hp_target(text):
    # Nixpkgs wraps original Python script (hp-toolbox symlink resolves
    # to share/hplip/toolbox.py). Match exact argv and UID, never hp-upgrade
    # or hp-systray and never launch a different entry point.
    helper=r"""hp_owned_toolbox() {
  local hp_entry hp_home
  hp_entry=$(readlink -f "$(command -v hp-toolbox)")
  case "$hp_entry" in /nix/store/*-hplip-3.26.6/bin/hp-toolbox) ;; *) return 1;; esac
  hp_home="$(dirname "$(dirname "$hp_entry")")"
  test -f "$hp_home/share/hplip/toolbox.py" || return 1
  "$python" - "$uid" "$hp_entry" "$hp_home/share/hplip/toolbox.py" <<'PYHP'
import pathlib,sys
uid=int(sys.argv[1]); allowed={x.encode() for x in sys.argv[2:]}
for p in pathlib.Path('/proc').iterdir():
    if not p.name.isdigit():continue
    try:
        # Exact effective UID and exact NUL-delimited argv, no broad pgrep.
        status=(p/'status').read_text()
        line=next(x for x in status.splitlines() if x.startswith('Uid:'))
        if int(line.split()[2])!=uid:continue
        args=(p/'cmdline').read_bytes().split(b'\0')
        if any(a in allowed for a in args):
            print('NATIVE_HP_ACTUAL_TOOLBOX_PROCESS',p.name)
            raise SystemExit(0)
    except (OSError,ValueError,StopIteration):continue
raise SystemExit(1)
PYHP
}
"""
    text=one(text,'case "$phase" in\n',helper+'case "$phase" in\n')
    text=one(text,'for _ in {1..30}; do pgrep -u "$user" -f hp-toolbox >/dev/null && break; sleep 1; done','for _ in {1..30}; do hp_owned_toolbox && break; sleep 1; done')
    text=one(text,'  pgrep -u "$user" -f hp-toolbox >/dev/null\n  echo RC4_HP_NATIVE_ENTRY_OPEN_PASS','  hp_owned_toolbox\n  echo RC4_HP_NATIVE_ENTRY_OPEN_PASS')
    text=one(text,'hplip-running)\n  pgrep -u "$user" -f hp-toolbox >/dev/null','hplip-running)\n  hp_owned_toolbox')
    # The generic launch command may not be exposed in KDE's PATH.
    # Resolve exact gio from the running, immutable closure; run as user.
    text=one(text,'  as_user gio launch "${entries[0]}"',r"""  gio_entry=""
  while read -r store; do
    case "$store" in /nix/store/*-glib-[0-9]*-bin|/nix/store/*-glib-[0-9]*) ;; *) continue;; esac
    if test -x "$store/bin/gio" && as_user test -x "$store/bin/gio"; then gio_entry="$store/bin/gio"; break; fi
  done < <(nix-store -qR /run/current-system)
  test -n "$gio_entry" || { echo NATIVE_HP_GIO_UNAVAILABLE; exit 4; }
  echo "NATIVE_HP_GIO_EXECUTABLE $gio_entry"
  as_user "$gio_entry" launch "${entries[0]}" """.rstrip())
    return text

def bazaar_catalog(text):
    old="        self.lab.wait_text(r'buscar aplicaciones|search applications|explorar categorias|explore categories',tag='bazaar-catalog-loaded',timeout=180)"
    new="""        deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            catalog=norm(self.lab.fulltext('bazaar-catalog-loaded'))
            groups=(r'\\b(explorar|explore)\\b',r'\\b(biblioteca|library)\\b',r'\\b(buscar|search)\\b',r'\\b(tendencia|tendencias|trending|novedades|new releases|actualizad[oa]s?|updated)\\b')
            if all(re.search(group,catalog) for group in groups):break
            time.sleep(3)
        else:raise RuntimeError('Actual Bazaar catalog control/content not observed')"""
    return one(text,old,new)

def bazaar_remove_observed(text):
    old="""        self.lab.wait_text(r'eliminar calculadora|desinstalar calculadora|quitar calculadora|remove calculator|uninstall calculator',tag='bazaar-remove-exact-confirmation',timeout=45)
        self.lab.click_text(r'^quitar$|^eliminar$|^desinstalar$|^remove$|^uninstall$',timeout=30)"""
    new="""        # Earlier exact install proof and explicit remove click remain.
        # Bazaar may remove directly rather than presenting a second dialog.
        deadline=time.monotonic()+60
        confirmation=False
        while time.monotonic()<deadline:
            screen=self.lab.screen('bazaar-remove-after-exact-click')
            prompt=self.lab.find_text(r'eliminar calculadora|desinstalar calculadora|quitar calculadora|remove calculator|uninstall calculator',screen)
            if prompt:
                self.lab.click_text(r'^quitar$|^eliminar$|^desinstalar$|^remove$|^uninstall$',timeout=30,region=(.20,.20,.85,.85),tag='bazaar-remove-exact-confirmation')
                confirmation=True
                break
            if (self.lab.find_text(r'^calculadora$|^calculator$',screen,(.18,.05,.70,.23))
                and self.lab.find_text(r'gnome',screen,(.18,.10,.72,.28))
                and self.lab.find_text(r'^instalar$|^install$|^descargar$|^download$',screen,(.65,.07,.92,.25))):
                probe=self.app('bazaar-calc-removed',timeout=30,check=False)
                if self.lab.last_guest_rc==0 and 'RC3_BAZAAR_GUI_CALCULATOR_REMOVED_PASS' in probe:break
            time.sleep(2)
        else:
            self.lab.fulltext('bazaar-remove-unverified')
            probe=self.app('bazaar-calc-removed',timeout=30,check=False)
            print('NATIVE_BAZAAR_REMOVE_UNVERIFIED_DIAGNOSTIC',self.lab.last_guest_rc,'RC3_BAZAAR_GUI_CALCULATOR_REMOVED_PASS' in probe,flush=True)
            raise RuntimeError('No verified calculator removal or confirmation')"""
    text=one(text,old,new)
    text=one(text,"self.wait_bazaar_action(r'^instalar$|^install$','bazaar-calculator-removed',90)",
      "self.wait_bazaar_action(r'^instalar$|^install$|^descargar$|^download$','bazaar-calculator-removed',90)")
    return one(text,"return 'Actual Bazar confirmation for exact Calculator; verified absent both user/system Flatpak'",
      "return ('Actual Bazaar confirmation' if confirmation else 'Actual direct Bazaar removal')+' for exact Calculator; verified absent both user/system Flatpak'")

def hp_ui(text):
    return one(text,"self.lab.wait_text(r'hp device manager|hp device|no installed|no hp devices|setup device|gestor de dispositivos|dispositivos hp',tag='hp-native-window',timeout=100)",
      "self.lab.wait_text(r'no installed hp devices|no hp devices (found|installed)|no se (han )?encontrado dispositivos hp|no hay dispositivos hp|(?s:hp device manager.*setup device|setup device.*hp device manager|gestor de dispositivos hp.*configurar dispositivo|configurar dispositivo.*gestor de dispositivos hp)',tag='hp-native-window',timeout=100)")

def status_desktop_launch(text):
    phase=r"""stable-status-launch)
  entry=$(readlink -f /run/current-system/sw/share/applications/ayusos-stable-update-status.desktop)
  launcher=$(readlink -f /run/current-system/sw/bin/ayusos-stable-update-gui)
  case "$entry" in /nix/store/*/share/applications/ayusos-stable-update-status.desktop) ;; *) exit 2;; esac
  case "$launcher" in /nix/store/*/bin/ayusos-stable-update-gui) ;; *) exit 2;; esac
  test -f "$entry"; test -x "$launcher"
  grep -Fxq "Exec=$launcher --status" "$entry"
  grep -Fxq 'Name=AyusOS · Actualizaciones' "$entry"
  sid=$(loginctl show-user "$uid" -p Display --value)
  test -n "$sid"
  test "$(loginctl show-session "$sid" -p User --value)" = "$uid"
  test "$(loginctl show-session "$sid" -p Active --value)" = yes
  test "$(loginctl show-session "$sid" -p Remote --value)" = no
  case "$(loginctl show-session "$sid" -p Type --value)" in x11|wayland) ;; *) exit 2;; esac
  gio_entry=""
  while read -r store; do
    case "$store" in /nix/store/*-glib-[0-9]*-bin|/nix/store/*-glib-[0-9]*) ;; *) continue;; esac
    if test -x "$store/bin/gio" && as_user test -x "$store/bin/gio"; then gio_entry="$store/bin/gio"; break; fi
  done < <(nix-store -qR /run/current-system)
  test -n "$gio_entry"
  as_user "$gio_entry" launch "$entry"
  echo NATIVE_STATUS_EXACT_DESKTOP_ENTRY_LAUNCHED_AS_ACTIVE_USER
  ;;
"""
    return one(text,'case "$phase" in\n','case "$phase" in\n'+phase)

def renderer_scope(text):
    phase=r"""kwin-renderer)
  test "$de" = kde
  sid=$(loginctl show-user "$uid" -p Display --value)
  test -n "$sid"
  test "$(loginctl show-session "$sid" -p User --value)" = "$uid"
  test "$(loginctl show-session "$sid" -p Active --value)" = yes
  test "$(loginctl show-session "$sid" -p Remote --value)" = no
  test "$(loginctl show-session "$sid" -p Type --value)" = wayland
  as_user "$python" /mnt/guest/kwin-renderer-probe.py
  ;;
"""
    return one(text,'case "$phase" in\n','case "$phase" in\n'+phase)

def user_home_cwd(text, display=False):
    # runuser without a login shell inherits root's CWD (/root). Even
    # absolute input files may fail when wrapped GUI tools call cd "$PWD".
    # Existing verified home path and user stay unchanged. Do not use
    # login-shell environment or alter user config.
    common='as_user() { runuser -u "$user" -- env HOME="$home" XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus"'
    end=' "${display_env[@]}" "$@"; }' if display else ' "$@"; }'
    original=common+end
    fixed=original.replace('as_user() { runuser','as_user() ( cd -- "$home" && runuser',1).replace('; }',' )',1)
    return one(text,original,fixed)

def main(src,dest,source_commit='66d74ed46fc9a967df3224240269f98eef7e673b'):
    if not re.fullmatch(r'[a-f0-9]{40}',source_commit):raise ValueError('actual source commit')
    src,dest=Path(src),Path(dest)
    for name,pin in PINS.items():
        raw=(src/name).read_bytes()
        if blob_sha(raw)!=pin:raise ValueError('prior RC4 reviewed blob changed '+name)
        out=dest/name
        out.parent.mkdir(parents=True,exist_ok=True)
        if name=='rc3_vm.py':raw=transform(raw.decode()).encode()
        elif name=='run-rc4-qa.py':
            raw=raw.replace(b'53ce7e0708052729b4689f26026750c5a652d9e9',source_commit.encode()).replace(b'4d89607e50c7f4b23a685efd40ad3bdf6ce8e420',b'ec861e110633bdf9319ceb9c25671a51bd6a061e')
            raw=bazaar_remove_observed(bazaar_catalog(hp_ui(raw.decode()))).encode()
        elif name in ('guest-tools/apps/rc3_apps.sh','guest-tools/rc4-targeted.sh'):
            raw=raw.replace(b'RC4-DEVELOPMENT',b'(1\\.0|987\\.0)-STABLE')
            if name.endswith('rc3_apps.sh'):
                raw=raw.replace(b'@10.0.2.2/ayusos',b'@192.0.2.1/ayusos')
                raw=user_home_cwd(raw.decode()).encode()
            else:raw=user_home_cwd(renderer_scope(status_desktop_launch(hp_target(raw.decode()))),display=True).encode()
        # Don't run old guest-validate.sh (RC4's absent channel requirement).
        out.write_bytes(raw)
if __name__=='__main__':main(*sys.argv[1:])

