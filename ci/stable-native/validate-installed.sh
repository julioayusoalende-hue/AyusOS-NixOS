#!/bin/bash
# Machine readbacks on disposable exact first-stable installs. Never on host.
set -euo pipefail
ed="$1" firmware="$2" mode="$3" lock="$4" cfgsha="$5" pinsha="$6" managedsha="$7" sourcesha="$8" variant="$9"
case "$ed" in kde|xfce);; *) exit 2;; esac
case "$firmware" in bios|uefi);; *) exit 2;; esac
case "$mode" in live|installed);; *) exit 2;; esac
case "$variant" in refuse|plain|encrypted);; *) exit 2;; esac
test "$(id -u)" = 0
case "$(systemd-detect-virt)" in kvm|qemu);; *) exit 1;; esac
serial() { cat "/sys/class/block/$1/serial" 2>/dev/null || cat "/sys/class/block/$1/device/serial"; }
test "$(serial vda):$(serial vdb)" = "ayusos-rc3-$ed-main:ayusos-rc3-$ed-bak"
findmnt -no OPTIONS /mnt/guest | grep -qw ro
if [ "$firmware" = uefi ]; then test -d /sys/firmware/efi; else test ! -d /sys/firmware/efi; fi
grep -Eq '^ID="?ayusos"?$' /etc/os-release
grep -Eq '^AYUSOS_RELEASE="?1.0-STABLE"?$' /etc/os-release
if [ "$mode" = live ]; then
 test -e /etc/ayusos/live
 test ! -e /etc/ayusos/stable-channel.json
 test ! -e /etc/ayusos/testing-channel.json
 if systemctl is-active --quiet ayusos-stable-update.timer; then exit 1; fi
 # Actual live closure (no NVIDIA proprietary/open driver module package present).
 nix-store -qR /run/current-system > /tmp/ayusos-live-native-closure
 if grep -Ei '/[^/]+-(nvidia-x11|nvidia-settings|nvidia-persistenced|nvidia-open|nvidia-kernel)(-|$)' /tmp/ayusos-live-native-closure; then exit 1; fi
 test -z "$(lsmod | awk '$1~/^nvidia/{print $1}')"
 echo "NATIVE_LIVE_${firmware^^}_NO_PROPRIETARY_PASS"
 exit 0
fi
test ! -e /etc/ayusos/live
test "$(findmnt -no FSTYPE /)" = btrfs
findmnt -no UUID / | grep -Fx "$(findmnt -no UUID /home)"
test -s /var/lib/ayusos/factory/manifest.json
btrfs subvolume show /var/lib/ayusos/factory/root | grep -q UUID:
test "$firmware" = uefi
case "$variant" in
encrypted)
 cryptsetup luksDump /dev/vda2 | grep -Eq '^Version:[[:space:]]+2$'
 test -f /boot/grub/grub.cfg
 find /boot/EFI -iname '*.efi' -print | grep -q .
 echo NATIVE_UEFI_LUKS2_BTRFS_GRUB_PASS;;
plain)
 test -f /boot/grub/grub.cfg
 # Plain root on actual disk, not a mapper or virtual encryption layer.
 findmnt -no SOURCE / | grep -Eq '^/dev/vda[0-9]+\['
 test "$(lsblk -nr -o FSTYPE /dev/vda | grep -c crypto_LUKS || true)" = 0
 find /boot/EFI -iname '*.efi' -print | grep -q .
 echo NATIVE_UEFI_PLAIN_BTRFS_GRUB_PASS;;
*) exit 2;;
esac
test "$(sha256sum /etc/nixos/flake.lock | cut -d' ' -f1)" = "$lock"
test "$(stat -c '%u:%a' /etc/nixos/ayusos/config/managed-packages.json)" = "0:644"
test "$(stat -c '%u:%a' /etc/nixos/ayusos/config/kwinrc)" = "0:644"
test "$(stat -c '%u:%a' /etc/nixos/ayusos/config/dolphinrc)" = "0:644"
test "$(stat -c '%u:%a' /etc/nixos/ayusos/config/stable-source-paths.json)" = "0:644"
test "$(stat -c '%u:%a' /etc/nixos/ayusos)" = "0:755"
find /etc/nixos/ayusos -type f -perm /022 -print | grep -q . && exit 1
test -s /etc/nixos/hardware-configuration.nix
echo NATIVE_READONLY_STORE_INSTALL_WRITABLE_SECURE_CONFIG_PASS
test "$(sha256sum /etc/nixos/ayusos/config/stable-channel.json | cut -d' ' -f1)" = "$cfgsha"
test "$(sha256sum /etc/ayusos/stable-update-public.pem | cut -d' ' -f1)" = f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c
test ! -e /etc/ayusos/testing-channel.json
test ! -e /etc/ayusos/update-public.pem
test -x /run/current-system/sw/bin/ayusos-stable-update
test -x /run/current-system/sw/bin/ayusos-stable-update-gui
systemctl is-active --quiet ayusos-stable-update.timer
test "$(systemctl show ayusos-stable-update.timer -p Persistent --value)" = yes
test "$(systemctl show ayusos-stable-update.timer -p RandomizedDelayUSec --value)" = 2h
systemctl show ayusos-stable-update.timer -p TimersCalendar --value | grep -Eq 'daily|00:00:00'
test -z "$(ip route show default)"
for path in /sys/class/net/*; do
 [[ "${path##*/}" = lo ]] && continue
 test "$(cat "$path/carrier" 2>/dev/null || echo 0)" != 1
done
case "$ed" in kde) pgrep -u rc3test plasmashell;; xfce) pgrep -u rc3test xfce4-panel;; esac
while read -r sid _; do
 test -n "$sid" || continue
 test "$(loginctl show-session "$sid" -p Name --value)" = rc3test || continue
 case "$(loginctl show-session "$sid" -p Type --value)" in x11|wayland) found=1;; esac
done < <(loginctl --no-legend list-sessions)
test "${found:-0}" = 1
test "$(realpath /run/booted-system)" = "$(realpath /nix/var/nix/profiles/system)"
# Compare exact managed catalogue by actual file hashes, not desired Nix text.
p=$(nix-store -qR /run/current-system | grep -E '/[^/]+-python3-[0-9]+\.[0-9]+\.[0-9]+$' | while read -r f; do [ ! -x "$f/bin/python3" ] || { echo "$f/bin/python3"; break; }; done)
"$p" - "$pinsha" "$managedsha" "$sourcesha" <<'PY2'
import hashlib,json,pathlib,sys
root=pathlib.Path('/etc/nixos/ayusos')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
paths=json.loads((root/'config/stable-source-paths.json').read_bytes())
cat=json.loads(pathlib.Path('/etc/ayusos/stable-managed-source.json').read_bytes())
assert paths==sorted(set(paths)) and cat=={name:sha(root/name) for name in paths}
cfg=json.loads(pathlib.Path('/etc/ayusos/stable-channel.json').read_bytes())
assert cfg==json.loads((root/'config/stable-channel.json').read_bytes())
assert cfg['schemaVersion']==4 and cfg['autoApply'] is True and cfg['channel']=='STABLE' and cfg['minEdgeSequence']>=1
assert cfg['url']=='https://raw.githubusercontent.com/julioayusoalende-hue/AyusOS-NixOS/stable-channel'
assert cfg['keySha256']==sha(pathlib.Path('/etc/ayusos/stable-update-public.pem'))
canon=lambda x:json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
hashraw=lambda x:hashlib.sha256(x).hexdigest()
pin=json.loads(pathlib.Path('/etc/nixos/flake.lock').read_bytes())['nodes']['nixpkgs']['locked']
triple=[hashraw(canon(pin)),sha(root/'config/managed-packages.json'),hashraw(canon(cat))]
assert triple==sys.argv[1:]
print('NATIVE_INITIAL_INDEX_BASE_STATE',json.dumps(dict(zip(('nixpkgsSha256','managedSha256','sourceSha256'),triple)),sort_keys=True))
print('NATIVE_ACTUAL_MANAGED_CATALOGUE_AND_STABLE_TRUST_PASS')
PY2
echo NATIVE_OFFLINE_REAL_DESKTOP_AND_ORIGINAL_CHANNEL_TIMER_PASS
