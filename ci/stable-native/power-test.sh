#!/bin/bash
# Actual installed CLI negative via kernel virtual power_supply (if present)
# and separately unavailable-detection private namespace fixture.
set -euo pipefail
ed="$1" digest="$2"
case "$ed" in kde|xfce);; *) exit 2;; esac
[[ "$digest" =~ ^[0-9a-f]{64}$ ]]
test "$(id -u)" = 0
case "$(systemd-detect-virt)" in kvm|qemu);; *) exit 1;; esac
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$ed-main")" = /dev/vda
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$ed-bak")" = /dev/vdb
grep -Fq '"987.0-STABLE"' /etc/ayusos/release-identity.json
test ! -e /etc/ayusos/live
test -x "$(command -v systemd-ac-power)"
if [ "${3:-}" = acpi ]; then
  # The guest actually sees synthetic ACPI devices exposed by its QEMU
  # firmware. Refuse to infer battery state from mere fixture attachment.
  if systemd-ac-power; then echo NATIVE_ACPI_BATTERY_NOT_DETECTED_PENDING; exit 4; fi
  found=0
  for p in /sys/class/power_supply/*; do
    test -f "$p/type" || continue
    type=$(cat "$p/type")
    if [ "$type" = Battery ]; then
      if [ "$(cat "$p/present")" = 1 ] && [ "$(cat "$p/status")" = Discharging ]; then found=1; printf 'ACTUAL_SYSFS_BATTERY_DISCHARGING %s\n' "${p##*/}"; fi
    elif [ -f "$p/online" ]; then
      test "$(cat "$p/online")" = 0
    fi
  done
  test "$found" = 1
  test "$(ayusos-stable-update --apply "$digest")" = available
  test ! -e /var/lib/ayusos/stable-protected.json
  echo NATIVE_ACTUAL_ACPI_VIRTUAL_BATTERY_DISCHARGING_REFUSED_APPLY
  exit
fi
systemd-ac-power
if [ -d /sys/module/test_power ]; then echo 'Unexpected preexisting power simulator'; exit 1; fi
if modprobe -n test_power >/dev/null 2>&1; then
  modprobe test_power ac_online=off usb_online=off battery_status=discharging battery_present=true
  trap 'modprobe -r test_power' EXIT
  for i in $(seq 1 10); do if ! systemd-ac-power; then break; fi; sleep 1; done
  if systemd-ac-power; then echo 'Virtual power module did not expose actual discharging state'; exit 1; fi
  # The genuine product wrapper, explicit approved digest, actual kernel
  # virtual battery reported by systemd. The power gate must still defer.
  test "$(ayusos-stable-update --apply "$digest")" = available
  test ! -e /var/lib/ayusos/stable-protected.json
  echo NATIVE_ACTUAL_VIRTUAL_BATTERY_DISCHARGING_REFUSED_APPLY
  modprobe -r test_power; trap - EXIT
  systemd-ac-power
else
  echo NATIVE_VIRTUAL_BATTERY_MODULE_UNAVAILABLE_PENDING
fi
# Independent actual detector-unavailable negative. The private mount
# namespace hides only the actual executable; it is not replaced on disk.
# No production path, no policy monkeypatch, no synthetic success code.
power=$(readlink -f "$(command -v systemd-ac-power)")
case "$power" in /nix/store/*/bin/systemd-ac-power|/nix/store/*/lib/systemd/systemd-ac-power) ;; *) echo 'Unexpected power detector path'; exit 1;; esac
unshare --mount --propagation private bash -s -- "$power" "$digest" <<'SUB'
set -euo pipefail
mount --bind /dev/null "$1"
if systemd-ac-power; then echo 'Expected unavailable actual detector'; exit 1; fi
test "$(ayusos-stable-update --apply "$2")" = available
test ! -e /var/lib/ayusos/stable-protected.json
SUB
systemd-ac-power
echo NATIVE_ACTUAL_UNAVAILABLE_POWER_DETECTION_REFUSED_APPLY
