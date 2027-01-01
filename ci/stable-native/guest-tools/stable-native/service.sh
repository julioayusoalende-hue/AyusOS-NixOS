#!/bin/bash
set -euo pipefail
test "$(id -u)" = 0
test ! -e /etc/ayusos/live
case "$(systemd-detect-virt)" in kvm|qemu) ;; *) exit 1;; esac
serial() { cat "/sys/class/block/$1/serial" 2>/dev/null || cat "/sys/class/block/$1/device/serial"; }
case "$(serial vda):$(serial vdb)" in ayusos-rc3-kde-main:ayusos-rc3-kde-bak|ayusos-rc3-xfce-main:ayusos-rc3-xfce-bak) ;; *) exit 1;; esac
mountpoint -q /mnt/guest
tools=/mnt/guest/stable-native
phase="$1"
export PATH=/run/current-system/sw/bin:/run/wrappers/bin:/run/current-system/sw/sbin
# Reuse actual installed closure interpreters from official pins. No npm/pip, no unauthenticated package fetch.
paths=$(nix-store -qR /run/current-system)
python_path=$(printf '%s\n' "$paths" | grep -E '/[^/]+-python3-[0-9]+\.[0-9]+\.[0-9]+$' | while read -r p; do if test -x "$p/bin/python3"; then echo "$p/bin/python3"; break; fi; done)
openssl_path=$(printf '%s\n' "$paths" | grep -E '/[^/]+-openssl-[0-9].*-bin$|/[^/]+-openssl-[0-9]+\.[0-9]+\.[0-9]+[a-z]?$' | while read -r p; do if test -x "$p/bin/openssl"; then echo "$p/bin"; break; fi; done)
test -x "$python_path"
test -x "$openssl_path/openssl"
export PATH="$openssl_path:$PATH"
# Use service in installed VM, not host. Systemd unit reports genuine result.
systemd-run --quiet --wait --collect --pipe --unit="stable-native-lab-$phase" \
  --property=Type=oneshot --property=TimeoutStartSec=2700 \
  --setenv=PATH="$PATH" "$python_path" "$tools/driver.py" "$phase"
