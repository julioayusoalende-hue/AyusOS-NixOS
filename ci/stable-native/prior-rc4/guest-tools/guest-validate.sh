#!/usr/bin/env bash
# Run only in disposable installed guest, after normal GUI login, NIC down.
# Does not change package state, credentials or disks.
set -euo pipefail
ed=${1:?kde or xfce}
case "$ed" in kde|xfce) ;; *) exit 2;; esac
[ "$(id -u)" = 0 ]
case "$(systemd-detect-virt)" in kvm|qemu) ;; *) echo 'NOT A DISPOSABLE VM'; exit 1;; esac
serial() { cat "/sys/class/block/$1/serial" 2>/dev/null || cat "/sys/class/block/$1/device/serial"; }
[ "$(serial vda)" = "ayusos-rc3-$ed-main" ]
[ "$(serial vdb)" = "ayusos-rc3-$ed-bak" ]
grep -Eq '^ID="?ayusos"?$' /etc/os-release
grep -Eq '^AYUSOS_RELEASE="?RC4-DEVELOPMENT"?$' /etc/os-release
[ ! -e /etc/ayusos/live ]
[ -d /sys/firmware/efi ]
[ -b /dev/vda2 ]
[ "$(findmnt -no FSTYPE /)" = btrfs ]
cryptsetup luksDump /dev/vda2 | grep -Eq '^Version:[[:space:]]+2$'
findmnt -no UUID / | grep -Fx "$(findmnt -no UUID /home)"
test -s /var/lib/ayusos/factory/manifest.json
btrfs subvolume show /var/lib/ayusos/factory/root | grep -q 'UUID:'
echo 'UEFI_LUKS2_BTRFS_FACTORY_PASS'
lsblk -o NAME,SIZE,FSTYPE,PARTLABEL,MOUNTPOINTS
# Real graphical user session remains active on another VT.
id rc3test
case "$ed" in
 kde) pgrep -u rc3test plasmashell ;;
 xfce) pgrep -u rc3test xfce4-panel ;;
esac
while read -r sid _; do
  [ -n "$sid" ] || continue
  test "$(loginctl show-session "$sid" -p Name --value)" = rc3test || continue
  case "$(loginctl show-session "$sid" -p Type --value)" in
    x11|wayland) echo 'GRAPHICAL_RC3TEST_LOGIN_PASS'; found=1;;
  esac
done < <(loginctl --no-legend list-sessions)
test "${found:-0}" = 1
# Initial RC3 trust deliberately unconfigured: no production release key/url.
grep -qx null /etc/nixos/ayusos/config/testing-channel.json
test ! -e /etc/ayusos/update-public.pem
test ! -e /etc/ayusos/testing-channel.json
systemctl show ayusos-update.timer -p Persistent -p ActiveState
echo 'RC3_PRODUCTION_CHANNEL_FAIL_CLOSED_PASS'
# NIC link was disabled while QEMU paused, before boot. Prove offline.
test -z "$(ip route show default)"
for path in /sys/class/net/*; do
  [[ "${path##*/}" = lo ]] && continue
  state=$(cat "$path/carrier" 2>/dev/null || echo 0)
  test "$state" != 1
done
echo 'FIRST_BOOT_OFFLINE_PASS'
# These must have been installed before the first offline boot. A partial
# provision is NOT a successful offline-preinstallation gate.
test -f /var/lib/ayusos/default-flatpaks-installed
test ! -e /var/lib/ayusos/default-flatpaks-pending
for app in org.qbittorrent.qBittorrent org.kde.isoimagewriter; do
  test -f "/var/lib/ayusos/default-flatpak-$app-installed"
  origin=$(flatpak info --system --show-origin "$app")
  test "$origin" = flathub
  flatpak info --system "$app"
  test -s "/var/lib/flatpak/exports/share/applications/$app.desktop"
done
flatpak remotes --system --columns=name,url,options | awk '$1=="flathub" && ($2=="https://dl.flathub.org/repo/" || $2=="https://dl.flathub.org/repo") && $0 !~ /no-gpg-verify/{ok=1} END{exit !ok}'
echo 'BOTH_FLATPAKS_PREINSTALLED_OFFLINE_PASS'
# Compiler must not be added as a default executable.
if command -v g++ >/dev/null || command -v gcc >/dev/null; then
  echo 'Unexpected default compiler'; exit 1
fi
echo 'RC3_INSTALLED_OFFLINE_CORE_PASS'
