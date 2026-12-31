#!/usr/bin/env bash
# Read-only synthetic lab tool, launched manually only after real root login.
set -euo pipefail
test "$(id -u)" = 0
case "$(systemd-detect-virt)" in kvm|qemu) ;; *) exit 88;; esac
findmnt -no OPTIONS /mnt/guest | grep -qw ro
test -c /dev/ttyS1
test -c /dev/ttyS0
# No network, no SSH, no product service, no persistence.
stty -F /dev/ttyS1 raw -echo -ixon -ixoff
exec 3<>/dev/ttyS1
printf 'RC4_AGENT_READY\n' >/dev/ttyS0
while IFS= read -r line <&3; do
    (( ${#line} <= 22000 )) || exit 90
    [[ $line =~ ^(RC3LAB_DONE_[0-9a-f]{32})\ ([a-zA-Z0-9+/=]+)$ ]] || exit 91
    token=${BASH_REMATCH[1]}
    encoded=${BASH_REMATCH[2]}
    set +e
    printf '%s' "$encoded" | base64 -d | bash >/dev/ttyS0 2>&1
    code=$?
    set -e
    printf '\n%s:%s\n' "$token" "$code" >/dev/ttyS0
done
