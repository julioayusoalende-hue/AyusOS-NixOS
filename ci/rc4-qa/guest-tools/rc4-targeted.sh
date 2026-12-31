#!/usr/bin/env bash
# Strictly disposable native installed image. No external identities or disks.
set -Eeuo pipefail
trap 'rc=$?; echo "RC4_PROBE_FAILURE phase=$phase line=$LINENO status=$rc" >&2' ERR
export LC_ALL=C
de=${1:?}; phase=${2:?}; case "$de" in kde|xfce) ;; *) exit 2;; esac
[ "$(id -u)" = 0 ]
case "$(systemd-detect-virt)" in kvm|qemu) ;; *) exit 2;; esac
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$de-main")" = /dev/vda
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$de-bak")" = /dev/vdb
grep -Eq '^AYUSOS_RELEASE="?RC4-DEVELOPMENT"?$' /etc/os-release
test ! -e /etc/ayusos/live
user=rc3test; uid=$(id -u "$user"); home=$(getent passwd "$user" | cut -d: -f6); test "$home" = /home/rc3test
wrapper=$(readlink -f "$(command -v ayusos-factory-backend)")
case "$wrapper" in /nix/store/*/bin/ayusos-factory-backend) ;; *) exit 2 ;; esac
python=$(grep -oE '/nix/store/[a-z0-9]{32}-python3-[^: "]+/bin' "$wrapper" | head -n1)/python3
test -x "$python"
# Detect the real UID-owned executable, not truncated proc comm (the
# previous closure test already showed this distinction). Avoid switching VT.
# Only forward the four allowed display variables, never arbitrary environment.
mapfile -d '' -t display_env < <("$python" - "$uid" "$de" <<'PYDISPLAY'
import os,sys
uid=int(sys.argv[1]); needle='plasmashell' if sys.argv[2]=='kde' else 'xfce4-panel'
for p in os.listdir('/proc'):
    if not p.isdigit(): continue
    try:
        if os.stat('/proc/'+p).st_uid != uid: continue
        exe=os.readlink('/proc/'+p+'/exe')
        if not exe.startswith('/nix/store/') or needle not in exe:continue
        env=dict(x.split(b'=',1) for x in open('/proc/'+p+'/environ','rb').read().split(b'\0') if b'=' in x)
        if b'DISPLAY' not in env and b'WAYLAND_DISPLAY' not in env:continue
        for k in (b'DISPLAY',b'WAYLAND_DISPLAY',b'XAUTHORITY',b'XDG_SESSION_TYPE'):
            if k in env: sys.stdout.buffer.write(k+b'='+env[k]+b'\0')
        break
    except (OSError,ValueError):continue
else: raise SystemExit('No real UID-owned native desktop executable with display')
PYDISPLAY
)
test "${#display_env[@]}" -gt 0
test -S "/run/user/$uid/bus"
echo "RC4_NATIVE_UID_DISPLAY_READY $de"
as_user() { runuser -u "$user" -- env HOME="$home" XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" "${display_env[@]}" "$@"; }
icon() { busctl --json=short get-property org.freedesktop.Accounts "/org/freedesktop/Accounts/User$uid" org.freedesktop.Accounts.User IconFile | "$python" -c 'import json,sys;d=json.load(sys.stdin)["data"];print(d[0] if isinstance(d,list) else d)'; }
case "$phase" in
avatar-initial)
  gallery=/run/current-system/sw/share/plasma/avatars
  printf '%s  %s\n' 6dc510fb95a2e9ced4d7985ffb01c9e000f3434e689b84fc023fbefabb2d6c3c "$gallery/AyusOS Rolling.png" 2f761bfd2d141725d160c658a0d2d2f8d6e0ca1bd3afa0b8f26fd7d629366fb3 "$gallery/AyusOS Hacker.png" 1debabc2f1a974d66cb229430118036c46ac640de131d5811c65b45f61ecc709 "$gallery/AyusOS Blason.png" | sha256sum -c
  for _ in {1..30}; do test -f "$home/.local/state/ayusos/avatar-initial-v1" && break; sleep 2; done
  test -f "$home/.local/state/ayusos/avatar-initial-v1"
  cmp "$(icon)" "$gallery/AyusOS Rolling.png"
  cmp /etc/skel/.face "$gallery/AyusOS Rolling.png"
  # Actual AccountsService CreateUser method used by KDE, only within the lab.
  ! getent passwd rc4new
  busctl call org.freedesktop.Accounts /org/freedesktop/Accounts org.freedesktop.Accounts CreateUser ssi rc4new 'RC4 New' 0
  cmp /home/rc4new/.face /etc/skel/.face
  echo RC4_ACTUAL_CALAMARES_NEW_ACCOUNT_AND_ACCOUNTSERVICE_DEFAULT_PASS
  ;;
avatar-current)
  file=$(icon); test -f "$file"; test "$(stat -c %s "$file")" -lt 1000000
  printf 'RC4_ICON_SHA %s\n' "$(sha256sum "$file" | cut -d' ' -f1)"
  printf 'RC4_ICON_BASE64 '; base64 -w0 "$file"; echo
  ;;
avatar-select-xfce)
  test "$de" = xfce
  as_user busctl --system call org.freedesktop.Accounts "/org/freedesktop/Accounts/User$uid" org.freedesktop.Accounts.User SetIconFile s "/run/current-system/sw/share/plasma/avatars/AyusOS Hacker.png"
  ;;
avatar-reregister)
  as_user ayusos-register-avatar
  ;;
avatar-kcm)
  test "$de" = kde
  as_user systemd-run --user --collect --unit rc4-avatar-kcm systemsettings kcm_users
  ;;
animations-kcm)
  test "$de" = kde
  as_user systemd-run --user --collect --unit rc4-animations systemsettings kcm_animations
  ;;
plasma-panel-dialog)
  test "$de" = kde
  as_user busctl --user set-property org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell editMode b true
  as_user busctl --user call org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell evaluateScript s "panels()[0].showConfigurationInterface();"
  ;;
plasma-panel-close)
  test "$de" = kde
  as_user busctl --user set-property org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell editMode b false
  ;;
hplip-entry)
  mapfile -t entries < <(grep -l '^Exec=.*hp-toolbox' /run/current-system/sw/share/applications/*.desktop)
  test "${#entries[@]}" = 1
  entry=$(readlink -f "${entries[0]}")
  case "$entry" in /nix/store/*-hplip-*/share/applications/*.desktop) ;; *) echo "Unexpected HP entry: $entry"; exit 1;; esac
  hp="$(dirname "$(dirname "$(dirname "$entry")")")"
  test -x "$hp/bin/hp-toolbox"
  test -x "$hp/lib/cups/backend/hp"
  test -n "$(find "$hp/lib/sane" -name 'libsane-hpaio.so*' -print -quit)"
  test ! -f "$hp/share/hplip/plugin.spec"
  test -z "$(find "$hp/share/hplip" -path '*/plugins/*' -name '*.so' -print -quit)"
  grep -E '^(Name|Exec|Terminal)=' "$entry"
  # This is the actual installed desktop launcher, not a fixture-provided
  # app. The VM's real desktop application menu opens this entry next.
  echo RC4_HP_REAL_ENTRY_PACKAGE_PASS
  ;;
hplip-running)
  # hp-toolbox's wrapped Python process can be named toolbox.py (the
  # prior Xfce GUI was visible with no hp-toolbox pgrep match).
  "$python" - "$uid" <<'PYCMD'
import os,re,sys
uid=int(sys.argv[1])
pattern=re.compile(rb'/nix/store/[a-z0-9]{32}-hplip-[^/]+/(?:share/hplip/toolbox\.py|bin/(?:\.?hp-toolbox(?:-wrapped)?))')
for pid in os.listdir('/proc'):
    if not pid.isdigit():continue
    try:
        if os.stat('/proc/'+pid).st_uid!=uid:continue
        args=open('/proc/'+pid+'/cmdline','rb').read().split(b'\0')
        matched=[x for x in args if pattern.fullmatch(x)]
        if matched:
            print('RC4_REAL_HPLIP_GUI_PROCESS',pid,matched[0].decode());break
    except (OSError,ValueError):continue
else:raise SystemExit('Native HPLIP toolkit process not identified by exact package executable path')
PYCMD
  echo RC4_HP_NATIVE_ENTRY_OPEN_PASS
  ;;
kwin-effects)
  test "$de" = kde
  for effect in magiclamp scale; do
    as_user busctl --user call org.kde.KWin /Effects org.kde.kwin.Effects isEffectLoaded s "$effect" | tee /dev/stderr | grep -Fx 'b true'
  done
  echo RC4_ACTIVE_KWIN_EFFECTS_PASS
  ;;
*) exit 2;;
esac

