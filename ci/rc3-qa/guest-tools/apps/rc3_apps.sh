#!/usr/bin/env bash
# RC3 exact-image guest checks. Never execute against a user's installed system.
set -euo pipefail
export LC_ALL=C
de=${1:?kde or xfce}; phase=${2:?phase}
case "$de" in kde|xfce) ;; *) exit 2 ;; esac
test "$(id -u)" = 0
case "$(systemd-detect-virt)" in qemu|kvm) ;; *) echo 'NOT A LAB VM'; exit 2;; esac
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$de-main")" = /dev/vda
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$de-bak")" = /dev/vdb
test ! -e /etc/ayusos/live
grep -Eq '^AYUSOS_RELEASE="?RC3-TESTING"?$' /etc/os-release
user=rc3test
uid=$(id -u "$user")
home=$(getent passwd "$user" | cut -d: -f6)
test "$home" = /home/rc3test
wrapper=$(readlink -f "$(command -v ayusos-factory-backend)")
case "$wrapper" in /nix/store/*/bin/ayusos-factory-backend) ;; *) exit 2 ;; esac
python=$(grep -oE '/nix/store/[a-z0-9]{32}-python3-[^: "]+/bin' "$wrapper" | head -n1)/python3
test -x "$python"
state=/var/lib/ayusos
qbit=org.qbittorrent.qBittorrent
writer=org.kde.isoimagewriter
bazaar=io.github.kolunmi.Bazaar
as_user() { runuser -u "$user" -- env HOME="$home" XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" "$@"; }
wait_session() {
  test -S "/run/user/$uid/bus"
  if [ "$de" = kde ]; then pgrep -u "$uid" plasmashell >/dev/null; else pgrep -u "$uid" xfce4-panel >/dev/null; fi
}
stop_lab_apps() {
  # Only the three known Flatpak applications in this disposable lab account.
  # A Flatpak may outlive its initiating systemd-run unit (e.g. first-use modal).
  as_user systemctl --user stop rc3-app.service 2>/dev/null || true
  local app running
  running=$(as_user flatpak ps --columns=application)
  for app in "$qbit" "$writer" "$bazaar"; do
    if grep -Fxq "$app" <<<"$running"; then
      as_user flatpak kill "$app" || true
    fi
  done
  for _ in {1..20}; do
    running=$(as_user flatpak ps --columns=application)
    if ! grep -Fxq "$qbit" <<<"$running" && ! grep -Fxq "$writer" <<<"$running" && ! grep -Fxq "$bazaar" <<<"$running"; then
      return 0
    fi
    sleep 1
  done
  echo 'A synthetic Flatpak window/process is still active; refusing next GUI step' >&2
  return 1
}
app_start() {
  wait_session
  stop_lab_apps
  as_user systemd-run --user --collect --unit rc3-app "$@"
  for _ in {1..15}; do
    as_user systemctl --user is-active --quiet rc3-app.service && break
    sleep 1
  done
  as_user systemctl --user is-active rc3-app.service
  pid=$(as_user systemctl --user show rc3-app.service -p MainPID --value)
  test "$pid" -gt 0
  readlink "/proc/$pid/exe"
}
verify_app() {
  app=$1
  test "$(flatpak info --system --show-origin "$app")" = flathub
  flatpak info --system --show-commit "$app" | grep -Ex '[0-9a-f]{64}'
  flatpak info --system --show-runtime "$app"
  test -f "$state/default-flatpak-$app-installed"
  test -n "$(find -L /var/lib/flatpak/exports/share/applications -maxdepth 1 -name "$app.desktop" -print -quit)"
}
offline_link() {
  # Require actual disconnected virtual NIC, not merely a failed DNS query.
  found=0
  for nic in /sys/class/net/*; do
    [ "${nic##*/}" = lo ] && continue
    [ -f "$nic/carrier" ] || continue
    if [ "$(cat "$nic/carrier" 2>/dev/null || echo 0)" = 1 ]; then
      echo "Unexpected NIC carrier: ${nic##*/}" >&2; exit 1
    fi
    found=1
  done
  test -z "$(ip -4 route show default)"
  test -z "$(ip -6 route show default)"
}
case "$phase" in
core)
  test -d /sys/firmware/efi
  test -b /dev/vda2
  test "$(findmnt -no FSTYPE /)" = btrfs
  test "$(findmnt -no FSTYPE /home)" = btrfs
  cryptsetup luksDump /dev/vda2 | grep -Eq '^Version:[[:space:]]+2$'
  lsblk -o NAME,TYPE,FSTYPE,SERIAL,UUID
  test -f "$state/factory/manifest.json"
  test ! -e /etc/ayusos/testing-channel.json
  test ! -e /etc/ayusos/update-public.pem
  test "$(systemctl show ayusos-update.timer -p Persistent --value)" = yes
  test "$(systemctl show ayusos-update.timer -p ActiveState --value)" = active
  grep -qx null /etc/nixos/ayusos/config/testing-channel.json
  test "$(as_user xdg-mime query default x-scheme-handler/https)" = chromium-browser.desktop
  chromium --version
  ! command -v g++ || { echo "Compiler present in default profile"; exit 1; }
  echo RC3_UEFI_LUKS2_BTRFS_IDENTITY_PASS
  ;;
flatpak-offline)
  offline_link
  test -f "$state/default-flatpaks-installed"
  test ! -e "$state/default-flatpaks-pending"
  flatpak remotes --system --columns=name,url,options | awk '$1=="flathub" && $2 ~ /^https:\/\/dl\.flathub\.org\/repo\/?$/ && $0 !~ /no-gpg-verify/{ok=1} END{exit !ok}'
  verify_app "$qbit"
  verify_app "$writer"
  # The first installed boot is deliberately disconnected; these commits
  # must have been provisioned inside Calamares, not downloaded after login.
  stat -c '%n %s %y' "$state/default-flatpaks-installed" "$state/default-flatpak-$qbit-installed" "$state/default-flatpak-$writer-installed"
  journalctl -b -u ayusos-default-flatpaks.service --no-pager -n 25
  echo RC3_FLATPAK_PREINSTALLED_OFFLINE_PASS
  ;;
activate-gui)
  # Only activate the exact local synthetic account's graphical logind
  # session. No DPMS/profile configuration changes and no host sessions.
  sid=$(loginctl show-user "$uid" -p Display --value)
  [[ "$sid" =~ ^[A-Za-z0-9._-]+$ && "$sid" != -* ]]
  test "$(loginctl show-session "$sid" -p User --value)" = "$uid"
  test "$(loginctl show-session "$sid" -p Remote --value)" = no
  case "$(loginctl show-session "$sid" -p Type --value)" in x11|wayland) ;; *) exit 1;; esac
  loginctl activate "$sid"
  for _ in {1..10}; do
    test "$(loginctl show-session "$sid" -p Active --value)" = yes && break
    sleep 1
  done
  test "$(loginctl show-session "$sid" -p Active --value)" = yes
  echo RC3_ACTUAL_LOCAL_GRAPHICAL_SESSION_ACTIVE
  ;;
notice-start)
  wait_session
  # Use actual packaged status UI directly, no Alt-F2 or history text.
  as_user systemctl --user stop rc3-notice.service 2>/dev/null || true
  as_user systemd-run --user --collect --unit rc3-notice ayusos-update-notifications --status
  for _ in {1..10}; do
    as_user systemctl --user is-active --quiet rc3-notice.service && break
    sleep 1
  done
  as_user systemctl --user is-active rc3-notice.service
  echo RC3_PACKAGED_NOTIFICATION_STATUS_STARTED
  ;;
start-qbit) app_start flatpak run --system "$qbit" ;;
start-writer) app_start flatpak run --system "$writer" ;;
start-bazaar)
  wait_session
  stop_lab_apps
  # Launch the actual pinned desktop entry, as the user does in panel/menu.
  entry=/run/current-system/sw/share/applications/io.github.kolunmi.Bazaar.desktop
  test -f "$entry"
  # Validate the exact immutable desktop launcher, no shell eval.
  launcher=$(sed -n 's|^Exec=\(/nix/store/[a-z0-9]*-ayusos-launch-bazaar/bin/ayusos-launch-bazaar\) %U$|\1|p' "$entry" | sort -u)
  test -n "$launcher" && test -x "$launcher"
  app_start "$launcher"
  for _ in {1..30}; do
    as_user flatpak ps --columns=application | grep -Fxq "$bazaar" && break
    sleep 1
  done
  as_user flatpak ps --columns=application | grep -Fxq "$bazaar"
  echo RC3_ACTUAL_BAZAAR_DESKTOP_LAUNCH_PASS
  ;;
start-thunderbird)
  as_user mkdir -p "$home/tb-probe"
  app_start thunderbird --offline --no-remote --profile "$home/tb-probe"
  ;;
thunderbird-check)
  "$python" - "$home/tb-probe/extensions.json" <<'PY'
import json,sys
d=json.load(open(sys.argv[1]))
assert any(x.get('id')=='langpack-es-ES@thunderbird.mozilla.org' and x.get('active') and not x.get('appDisabled') for x in d['addons'])
print('RC3_THUNDERBIRD_LANGPACK_ACTIVE_PASS')
PY
  ;;
start-chromium)
  as_user mkdir -p "$home/chromium-probe"
  app_start chromium --user-data-dir="$home/chromium-probe" chrome://settings/appearance
  ;;
chromium-check)
  "$python" - "$home/chromium-probe/Default/Preferences" <<'PY'
import json,sys
p=json.load(open(sys.argv[1])); theme=p.get('browser',{}).get('theme',{})
print('Chromium initial theme fields',theme)
assert theme.get('user_color2')==-14244198,theme
assert theme.get('color_variant2')==1,theme
assert theme.get('color_scheme2')==0,theme
print('RC3_CHROMIUM_AGUAMARINA_PREFS_PASS')
PY
  ;;
chromium-customize)
  as_user "$python" - "$home/chromium-probe/Default/Preferences" <<'PY2'
import json,sys,pathlib
p=pathlib.Path(sys.argv[1]); data=json.loads(p.read_bytes()); data["browser"]["theme"]["user_color2"]=-16711936; data["browser"]["theme"]["color_scheme2"]=1; p.write_text(json.dumps(data,separators=(",",":")))
PY2
  echo RC3_SYNTHETIC_CHROMIUM_USER_PREF_SET
  ;;
chromium-check-custom)
  "$python" - "$home/chromium-probe/Default/Preferences" <<'PY2'
import json,sys
theme=json.load(open(sys.argv[1]))["browser"]["theme"]; assert theme["user_color2"]==-16711936 and theme["color_scheme2"]==1,theme; print("RC3_CHROMIUM_CUSTOM_PREF_PERSIST_PASS")
PY2
  ;;
stop-app)
  stop_lab_apps
  ;;
office)
  work=$(mktemp -d "$home/office-probe.XXXXXX")
  chown "$user:users" "$work"
  printf 'AyusOS RC3 oficina de laboratorio\n' > "$work/probe.txt"
  chmod 644 "$work/probe.txt"
  as_user libreoffice -env:UserInstallation="file://$work/profile" --headless --convert-to pdf --outdir "$work" "$work/probe.txt"
  test -s "$work/probe.pdf"
  head -c 5 "$work/probe.pdf" | grep -qx '%PDF-'
  sha256sum "$work/probe.pdf"
  echo RC3_OFFICE_PDF_PASS
  ;;
printing)
  systemctl is-active cups.socket
  lpstat -r | grep -i running
  ! ss -ltn | grep -E '0\.0\.0\.0:631|\[::\]:631'
  ! ss -ltn | grep -q ':445 '
  # Actual packaged open HP backend and SANE paths, never a physical printer.
  lpinfo -m > /tmp/rc3-printer-models.txt
  grep -Ei '(^hp:|hpcups|HP LaserJet|HP DeskJet)' /tmp/rc3-printer-models.txt | head -5 || true
  grep -Eiq '(^hp:|hpcups|HP LaserJet|HP DeskJet)' /tmp/rc3-printer-models.txt
  echo RC3_CUPS_LOCAL_ONLY_PASS
  ;;
scanner)
  install -d -o "$user" -g users /tmp/rc3-sane
  printf 'test\n' >/tmp/rc3-sane/dll.conf
  cp /etc/sane-config/test.conf /tmp/rc3-sane/test.conf
  chmod a+r /tmp/rc3-sane/*
  as_user env SANE_CONFIG_DIR=/tmp/rc3-sane LD_LIBRARY_PATH=/etc/sane-libs     scanimage -d test:0 --resolution 25 --format=pnm -x 20 -y 20 >"$home/virtual-scan.pnm"
  test "$(stat -c %s "$home/virtual-scan.pnm")" -gt 100
  sha256sum "$home/virtual-scan.pnm"
  as_user env SANE_CONFIG_DIR=/tmp/rc3-sane LD_LIBRARY_PATH=/etc/sane-libs scanimage -L | grep -F 'test:0'
  echo RC3_NATIVE_SANE_VIRTUAL_SCAN_PASS
  # The host must additionally see the actual ready scanner and a saved GUI scan.
  # Never count the CLI-generated PNM or an OCR 'No se detectó ningún escáner'.
  for suffix in png jpg pdf; do
    test ! -e "$home/rc3-scanner-gui.$suffix"
    test ! -L "$home/rc3-scanner-gui.$suffix"
  done
  touch /tmp/rc3-scanner-gui-start
  if [ "$de" = kde ]; then
    scanner=skanlite
  else
    scanner=simple-scan
  fi
  # Exact native installed programs. Help is diagnostic only: a wrapper may
  # fail help in a transient service even when its real GUI works. Evidence
  # requires the actual device in the running GUI and a real saved scan.
  help=$(as_user systemd-run --user --wait --pipe --collect --unit rc3-scanner-help env LC_ALL=C SANE_CONFIG_DIR=/tmp/rc3-sane LD_LIBRARY_PATH=/etc/sane-libs "$scanner" --help 2>&1 || true)
  printf '%s\n' "$help" | sed -n '1,30p'
  if [ "$de" = kde ]; then
    app_start env SANE_CONFIG_DIR=/tmp/rc3-sane LD_LIBRARY_PATH=/etc/sane-libs "$scanner" --device test:0
  else
    app_start env SANE_CONFIG_DIR=/tmp/rc3-sane LD_LIBRARY_PATH=/etc/sane-libs "$scanner" test:0
  fi
  # Check the effective environment after the real Nix wrapper execs.
  # Only extract these two known test values; never print a process environment.
  pid=$(as_user systemctl --user show rc3-app.service -p MainPID --value)
  test "$pid" -gt 0
  "$python" - "$pid" <<'PYENV'
from pathlib import Path
import sys
entries=Path('/proc/'+sys.argv[1]+'/environ').read_bytes().split(b'\0')
wanted={}
for entry in entries:
    key,sep,value=entry.partition(b'=')
    if sep and key in (b'SANE_CONFIG_DIR',b'LD_LIBRARY_PATH'):
        wanted[key]=value
assert wanted.get(b'SANE_CONFIG_DIR')==b'/tmp/rc3-sane','Scanner wrapper replaced synthetic SANE config'
assert b'/etc/sane-libs' in wanted.get(b'LD_LIBRARY_PATH',b'').split(b':'),'Scanner wrapper removed SANE backend path'
print('RC3_SCANNER_EFFECTIVE_SANE_ENV_PASS')
PYENV
  echo RC3_SCANNER_EXPLICIT_TEST_DEVICE_LAUNCHED
  ;;
scanner-saved)
  # Host has independently seen explicit test device + scan preview; validate
  # the GUI-created synthetic document, NOT the CLI PNM. Save exactly one of
  # /home/rc3test/rc3-scanner-gui.png|.jpg|.pdf using the real frontend.
  "$python" - "$home" "$uid" <<'PYSCAN'
from pathlib import Path
import hashlib,stat,struct,sys
home=Path(sys.argv[1]);uid=int(sys.argv[2]);stamp=Path('/tmp/rc3-scanner-gui-start').stat().st_mtime_ns
files=[home/('rc3-scanner-gui.'+ext) for ext in ('png','jpg','pdf')]
files=[p for p in files if p.exists() or p.is_symlink()]
assert len(files)==1,'Expected exactly one explicit GUI output'
p=files[0];info=p.lstat()
assert stat.S_ISREG(info.st_mode) and info.st_uid==uid and info.st_size>1000 and info.st_mtime_ns>=stamp,'Unsafe/stale/empty GUI scan output'
data=p.read_bytes()
if p.suffix=='.png':
    assert data.startswith(b'\x89PNG\r\n\x1a\n') and data[12:16]==b'IHDR' and b'IDAT' in data and b'IEND' in data
    w,h=struct.unpack('>II',data[16:24]);assert w>0 and h>0
elif p.suffix=='.jpg':
    assert data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9')
else:
    assert data.startswith(b'%PDF-') and b'%%EOF' in data[-2048:]
print('RC3_SCANNER_GUI_SAVED_PASS',p.name,len(data),hashlib.sha256(data).hexdigest())
PYSCAN
  ;;
desktop-customize)
  wait_session
  if [ "$de" = kde ]; then
    as_user busctl --user call org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell evaluateScript s "var p=panels(); if(p.length!==1) throw Error('panel count'); p[0].height=46; print(String(p[0].height));" | grep -q 46
    as_user kwriteconfig6 --file kdeglobals --group KDE --key AnimationDurationFactor 0.75
    as_user kwriteconfig6 --file dolphinrc --group General --key RememberOpenedTabs true
    as_user kwriteconfig6 --file ktrashrc --group "$home/.local/share/Trash" --key Percent 0.02
  else
    as_user xfconf-query -c xfce4-panel -p /plugins/plugin-9/width-at-44 -s 210
    as_user xfconf-query -c xfce4-panel -p /plugins/plugin-5/icon-size -s 24
  fi
  echo RC3_SYNTHETIC_USER_DESKTOP_PREFERENCES_SET
  ;;
desktop-persist)
  wait_session
  if [ "$de" = kde ]; then
    as_user busctl --user call org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell evaluateScript s "print(String(panels().length)+':'+String(panels()[0].height));" | grep -q "1:46"
    test "$(as_user kreadconfig6 --file kdeglobals --group KDE --key AnimationDurationFactor)" = 0.75
    test "$(as_user kreadconfig6 --file dolphinrc --group General --key RememberOpenedTabs)" = true
    test "$(as_user kreadconfig6 --file ktrashrc --group "$home/.local/share/Trash" --key Percent)" = 0.02
  else
    test "$(as_user xfconf-query -c xfce4-panel -p /plugins/plugin-9/width-at-44)" = 210
    test "$(as_user xfconf-query -c xfce4-panel -p /plugins/plugin-5/icon-size)" = 24
  fi
  echo RC3_DESKTOP_USER_PREFERENCES_PERSIST_PASS
  ;;
desktop)
  wait_session
  if [ "$de" = kde ]; then
    p="$home/.config/plasma-org.kde.plasma.desktop-appletsrc"
    test -s "$p"
    grep -E '^(plugin|launchers|AppletOrder|location|formfactor)=' "$p" | head -80
    grep -q 'plugin=org.kde.plasma.icontasks' "$p"
    # Match the actual exact seven ordered IDs from this pinned system;
    # LibreOffice Start Center and official Bazar use these desktop IDs.
    for _ in {1..30}; do
      if grep -Fq 'launchers=applications:org.kde.dolphin.desktop,applications:org.kde.konsole.desktop,applications:chromium-browser.desktop,applications:thunderbird.desktop,applications:startcenter.desktop,applications:io.github.kolunmi.Bazaar.desktop,applications:systemsettings.desktop' "$p"; then break; fi
      sleep 2
    done
    grep -Fxq 'launchers=applications:org.kde.dolphin.desktop,applications:org.kde.konsole.desktop,applications:chromium-browser.desktop,applications:thunderbird.desktop,applications:startcenter.desktop,applications:io.github.kolunmi.Bazaar.desktop,applications:systemsettings.desktop' "$p"
    echo RC3_KDE_EXACT_SEVEN_PINNED_APPS_PASS
    test "$(as_user kreadconfig6 --file kdeglobals --group KDE --key AnimationDurationFactor)" = 0.5
    for key in scaleEnabled maximizeEnabled magiclampEnabled fullscreenEnabled windowapertureEnabled slideEnabled; do
      test "$(as_user kreadconfig6 --file kwinrc --group Plugins --key "$key")" = true
    done
    test "$(as_user kreadconfig6 --file kwinrc --group Effect-scale --key Duration)" = 150
    test "$(as_user kreadconfig6 --file kwinrc --group Effect-scale --key InScale)" = 0.8
    test "$(as_user kreadconfig6 --file kwinrc --group Effect-scale --key OutScale)" = 0.8
    cfg=/etc/xdg/kwinrc; test -s "$cfg"
    grep -E '^(.*Enabled|Duration|.*Scale)=' "$cfg"
    for key in RememberOpenedTabs OpenExternallyCalledFolderInNewTab FilterBar AlwaysShowTabBar SplitView; do
      test "$(as_user kreadconfig6 --file dolphinrc --group General --key "$key")" = false
    done
    trash="$home/.local/share/Trash"
    test "$(as_user kreadconfig6 --file ktrashrc --group "$trash" --key UseSizeLimit)" = true
    test "$(as_user kreadconfig6 --file ktrashrc --group "$trash" --key Percent)" = 0.01
    test "$(as_user kreadconfig6 --file ktrashrc --group "$trash" --key LimitReachedAction)" = 0
    echo RC3_KDE_ANIMATION_DOLPHIN_CONFIG_PASS
    # Evaluate script only with real graphical session active. One native
    # property at a time records what is available; no unsafe script or
    # product settings change. Require exact native values, not code strings.
    for _ in {1..20}; do
      as_user busctl --user status org.kde.plasmashell >/dev/null 2>&1 && break
      sleep 1
    done
    shellpid=$(pgrep -u "$uid" plasmashell | head -1)
    test -n "$shellpid"
    case "$(readlink -f "/proc/$shellpid/exe")" in /nix/store/*/bin/*plasmashell*) ;; *) exit 1;; esac
    for field in length height location alignment lengthMode hiding opacity floating floatingApplets; do
      case "$field" in
        length) js='print(String(panels().length));'; want=1;;
        height) js='print(String(panels()[0].height));'; want=44;;
        location) js='print(String(panels()[0].location));'; want=bottom;;
        alignment) js='print(String(panels()[0].alignment));'; want=center;;
        lengthMode) js='print(String(panels()[0].lengthMode));'; want=fill;;
        hiding) js='print(String(panels()[0].hiding));'; want=none;;
        opacity) js='print(String(panels()[0].opacity));'; want=adaptive;;
        floating) js='print(String(panels()[0].floating));'; want=true;;
        floatingApplets) js='print(String(panels()[0].floatingApplets));'; want=true;;
      esac
      result=$(as_user busctl --user call org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell evaluateScript s "$js")
      printf 'KDE_NATIVE_PANEL_%s=%s\n' "$field" "$result"
      test "$result" = "s \"$want\"" || test "$result" = "s \"$want\\n\""
      test "$(pgrep -u "$uid" plasmashell | head -1)" = "$shellpid"
    done
    echo RC3_PLASMA_DOLPHIN_NATIVE_DEFAULTS_PASS
  else
    as_user xfconf-query -c xfce4-panel -lv
    test "$(as_user xfconf-query -c xfce4-panel -p /panels/panel-1/size)" = 44
    test "$(as_user xfconf-query -c xfce4-panel -p /plugins/plugin-5/icon-size)" = 22
    test "$(as_user xfconf-query -c xfce4-panel -p /plugins/plugin-9)" = ayusos-balance-spacer
    test "$(as_user xfconf-query -c xfce4-panel -p /panels | grep -Ex "[0-9]+" | paste -sd,)" = 1
    test "$(as_user xfconf-query -c xfce4-panel -p /panels/panel-1/plugin-ids | grep -Ex "[0-9]+" | paste -sd,)" = 9,1,2,3,4,5,6,7,8
    test "$(as_user xfconf-query -c xfce4-panel -p /plugins/plugin-9/width-at-44)" = 190
    test -f /etc/xdg/xfce4/panel/docklike.rc
    grep -Ei 'thunar|xfce4-terminal|chromium|thunderbird|libreoffice|bazaar|settings' /etc/xdg/xfce4/panel/docklike.rc
    echo RC3_XFCE_NATIVE_PANEL_DEFAULTS_PASS
  fi
  ;;
bazaar-check)
  test -f "$state/bazaar-installed"
  flatpak info --system "$bazaar"
  # Ensure later GUI transaction tests cannot pass using a pre-existing app.
  ! flatpak info --system org.gnome.Calculator >/dev/null 2>&1
  ! as_user flatpak info --user org.gnome.Calculator >/dev/null 2>&1
  echo RC3_BAZAAR_INSTALLED_PASS
  ;;
bazaar-calc-installed)
  if flatpak info --system org.gnome.Calculator >/dev/null 2>&1; then
    test "$(flatpak info --system --show-origin org.gnome.Calculator)" = flathub
  else
    test "$(as_user flatpak info --user --show-origin org.gnome.Calculator)" = flathub
  fi
  echo RC3_BAZAAR_GUI_CALCULATOR_INSTALLED_PASS
  ;;
bazaar-calc-removed)
  ! flatpak info --system org.gnome.Calculator >/dev/null 2>&1
  ! as_user flatpak info --user org.gnome.Calculator >/dev/null 2>&1
  echo RC3_BAZAAR_GUI_CALCULATOR_REMOVED_PASS
  ;;
smb-start)
  # Host is a disposable, loopback-only Samba test service. No real NAS.
  if [ "$de" = kde ]; then app_start dolphin 'smb://rc3share:rc3-share-only@10.0.2.2/ayusos'; else app_start thunar 'smb://rc3share@10.0.2.2/ayusos'; fi
  ;;
smb-check)
  test -f "$home/RC3SMB.txt"
  grep -Fx 'AyusOS RC3 authenticated SMB fixture' "$home/RC3SMB.txt"
  # The host provides the expected SHA in the guest tools fixture.
  h=$(sha256sum "$home/RC3SMB.txt" | cut -d' ' -f1)
  test "$h" = d3623042a2a40a84bc0f14ff00c6b6713b8846460d4e00b6b90147d8af3034f4
  echo "RC3_AUTHENTICATED_SMB_COPY_SHA256_PASS $h"
  ;;
voluntary-remove)
  # Test ONLY the disposable synthetic account/system; never script factory
  # removal on an actual user's installation.
  flatpak uninstall --system --noninteractive --assumeyes "$qbit"
  ! flatpak info --system "$qbit"
  test -f "$state/default-flatpak-$qbit-installed"
  test -f "$state/default-flatpaks-installed"
  systemctl start ayusos-default-flatpaks.service
  ! flatpak info --system "$qbit"
  verify_app "$writer"
  echo RC3_VOLUNTARY_REMOVAL_PERSISTENCE_PASS
  ;;
simulate-pending)
  # Explicitly simulate a partial installer state on this disposable VM.
  # The qBittorrent success marker is intentionally retained.
  flatpak uninstall --system --noninteractive --assumeyes "$writer"
  flatpak uninstall --system --unused --noninteractive --assumeyes
  rm -- "$state/default-flatpak-$writer-installed" "$state/default-flatpaks-installed"
  : > "$state/default-flatpaks-pending"
  ! flatpak info --system "$writer"
  ! flatpak info --system "$qbit"
  test -f "$state/default-flatpak-$qbit-installed"
  echo RC3_SIMULATED_PARTIAL_INSTALL_STATE_READY
  ;;
retry-offline)
  offline_link
  test -f "$state/default-flatpaks-pending"
  systemctl reset-failed ayusos-default-flatpaks.service || true
  systemctl start --no-block ayusos-default-flatpaks.service
  # The caller subsequently reconnects NIC only after an unsuccessful attempt.
  for _ in {1..180}; do
    result=$(systemctl show ayusos-default-flatpaks.service -p Result --value)
    state_now=$(systemctl show ayusos-default-flatpaks.service -p SubState --value)
    if [ "$result" = exit-code ] || [ "$result" = timeout ] || [ "$state_now" = auto-restart ]; then
      ! flatpak info --system "$writer"
      test -f "$state/default-flatpaks-pending"
      ! flatpak info --system "$qbit"
      echo RC3_OFFLINE_PENDING_RETRY_PASS
      exit 0
    fi
    sleep 2
  done
  journalctl -u ayusos-default-flatpaks.service --no-pager -n 60
  exit 1
  ;;
retry-online)
  # Do not manually kick the service: verify the scheduled automatic retry.
  for _ in {1..450}; do
    if [ -f "$state/default-flatpaks-installed" ]; then
      verify_app "$writer"
      test ! -e "$state/default-flatpaks-pending"
      ! flatpak info --system "$qbit"
      echo RC3_AUTOMATIC_RECONNECT_RETRY_PASS
      exit 0
    fi
    sleep 2
  done
  journalctl -u ayusos-default-flatpaks.service --no-pager -n 60
  exit 1
  ;;
factory-default-apps)
  verify_app "$qbit"
  verify_app "$writer"
  test -f "$state/default-flatpaks-installed"
  echo RC3_FACTORY_DEFAULT_FLATPAKS_PASS
  ;;
*) echo "Unknown phase $phase" >&2; exit 2 ;;
esac
