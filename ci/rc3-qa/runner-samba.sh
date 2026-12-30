#!/usr/bin/env bash
# A loopback-only synthetic SMB server, only on an ephemeral GitHub-hosted runner.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test -n "${RUNNER_TEMP:-}" && test -d "$RUNNER_TEMP"
work="$RUNNER_TEMP/rc3-samba"
case "${1:-}" in
start)
  test ! -e "$work"
  mkdir -m 755 "$work"
  for dir in share private state lock cache run; do mkdir "$work/$dir"; done
  chmod 755 "$work/share"
  chmod 700 "$work/private" "$work/state" "$work/lock" "$work/cache" "$work/run"
  printf 'AyusOS RC3 authenticated SMB fixture\n' >"$work/share/RC3SMB.txt"
  test "$(sha256sum "$work/share/RC3SMB.txt" | cut -d' ' -f1)" = d3623042a2a40a84bc0f14ff00c6b6713b8846460d4e00b6b90147d8af3034f4
  chmod 644 "$work/share/RC3SMB.txt"
  ! getent passwd rc3share >/dev/null
  sudo useradd --system --no-create-home --shell /usr/sbin/nologin rc3share
  cat >"$work/smb.conf" <<CONF
[global]
  server role = standalone server
  workgroup = WORKGROUP
  security = user
  map to guest = Never
  server min protocol = SMB2
  interfaces = 127.0.0.1
  bind interfaces only = yes
  smb ports = 445
  hosts allow = 127.0.0.1
  hosts deny = ALL
  passdb backend = tdbsam
  private dir = $work/private
  state directory = $work/state
  lock directory = $work/lock
  cache directory = $work/cache
  pid directory = $work/run
  log file = $work/log.%m
[ayusos]
  path = $work/share
  read only = yes
  browseable = yes
  guest ok = no
  valid users = rc3share
CONF
  sudo chown root:root "$work/private" "$work/state" "$work/lock" "$work/cache" "$work/run"
  sudo testparm -s "$work/smb.conf" >/dev/null
  printf 'rc3-share-only\nrc3-share-only\n' | sudo smbpasswd -c "$work/smb.conf" -s -a rc3share >/dev/null
  # Only loopback. Do not start any default machine-wide Samba service.
  sudo smbd --foreground --no-process-group --configfile="$work/smb.conf" >"$work/smbd.log" 2>&1 &
  for _ in {1..30}; do
    ss -ltn | grep -q '127.0.0.1:445 ' && break
    sleep 1
  done
  ss -ltn | grep -q '127.0.0.1:445 '
  ! ss -ltn | grep -E '0\.0\.0\.0:445 |\[::\]:445 |\*:445 '
  echo RC3_SYNTHETIC_LAB_SMB_LOOPBACK_READY
  ;;
stop)
  if [ -f "$work/run/smbd.pid" ]; then
    pid=$(sudo cat "$work/run/smbd.pid")
    if [[ "$pid" =~ ^[0-9]+$ ]] && sudo test -r "/proc/$pid/cmdline"; then
      if sudo cat "/proc/$pid/cmdline" | tr '\0' ' ' | grep -Fq "$work/smb.conf"; then sudo kill "$pid" || true; fi
    fi
  fi
  ;;
*) exit 2 ;;
esac
