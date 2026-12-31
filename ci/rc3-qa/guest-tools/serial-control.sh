#!/bin/sh
# Start ONLY from authenticated root TTY of disposable RC3 QEMU guest.
set -eu
[ "$(id -u)" = 0 ]
case "$(systemd-detect-virt)" in qemu|kvm) ;; *) exit 88;; esac
wrapper=$(readlink -f "$(command -v ayusos-factory-backend)")
case "$wrapper" in /nix/store/*/bin/ayusos-factory-backend) ;; *) exit 88;; esac
python=$(grep -oE '/nix/store/[a-z0-9]{32}-python3-[^: "]+/bin' "$wrapper" | head -n1)/python3
[ -x "$python" ]
exec "$python" "$(dirname "$0")/serial_control.py" "$@"
