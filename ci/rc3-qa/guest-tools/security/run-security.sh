#!/bin/sh
# Use exact Python from Nix closure; never invoke host Python or download.
set -eu
[ "$(id -u)" = 0 ]
case "$(systemd-detect-virt)" in kvm|qemu) ;; *) echo 'NOT A DISPOSABLE VM'; exit 1 ;; esac
wrapper=$(readlink -f "$(command -v ayusos-factory-backend)")
case "$wrapper" in /nix/store/*/bin/ayusos-factory-backend) ;; *) exit 2 ;; esac
python=$(grep -oE '/nix/store/[a-z0-9]{32}-python3-[^: "]+/bin' "$wrapper" | head -n1)/python3
[ -x "$python" ]
exec "$python" "$(dirname "$0")/rc3_security.py" "$@"
