#!/usr/bin/env bash
# A loopback-only synthetic SMB server, only on an ephemeral GitHub-hosted runner.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test -n "${RUNNER_TEMP:-}" && test -d "$RUNNER_TEMP"
# A dedicated /tmp directory avoids traversing the runner's private HOME
# as the synthetic Unix account. No permission changes to parent dirs.
test "${GITHUB_RUN_ID:-}" && [[ "$GITHUB_RUN_ID" =~ ^[0-9]+$ ]]
test "${GITHUB_RUN_ATTEMPT:-}" && [[ "$GITHUB_RUN_ATTEMPT" =~ ^[0-9]+$ ]]
work="/tmp/ayusos-rc3-samba-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
case "${1:-}" in
start)
  test ! -e "$work"
  mkdir -m 755 "$work"
  for dir in share private state lock cache run; do mkdir "$work/$dir"; done
  chmod 755 "$work/share"
  chmod 700 "$work/private"
  chmod 755 "$work/state" "$work/lock" "$work/cache" "$work/run"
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
  interfaces = lo
  bind interfaces only = yes
  smb ports = 445
  hosts allow = 127.0.0.1 ::1
  hosts deny = ALL
  passdb backend = tdbsam
  private dir = $work/private
  state directory = $work/state
  lock directory = $work/lock
  cache directory = $work/cache
  pid directory = $work/run
  ncalrpc dir = $work/run/ncalrpc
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
  # Only loopback. Do not start or use an unrelated Samba service.
  sudo systemctl stop smbd.service nmbd.service 2>/dev/null || true
  test -z "$(ss -H -ltn 'sport = :445')"
  sudo setsid --wait /usr/sbin/smbd --foreground --no-process-group --debug-stdout -d 2 -s "$work/smb.conf" >"$work/smbd.log" 2>&1 &
  serverpid=$!
  for _ in {1..30}; do
    ss -H -ltn 'sport = :445' | grep -Eq '127\.0\.0\.1:445|\[::1\]:445' && break
    kill -0 "$serverpid" 2>/dev/null || break
    sleep 1
  done
  if ! ss -H -ltn 'sport = :445' | grep -Eq '127\.0\.0\.1:445|\[::1\]:445'; then
    tail -80 "$work/smbd.log" || true
    ss -H -ltn 'sport = :445' || true
    exit 1
  fi
  if ss -H -ltn 'sport = :445' | grep -Ev '127\.0\.0\.1:445|\[::1\]:445'; then
    echo "Refusing Samba outside loopback" >&2
    tail -80 "$work/smbd.log" || true
    exit 1
  fi
  # Prove this is the protected synthetic fixture before using it via QEMU.
  auth="$work/client-auth"
  (umask 077; printf 'username = rc3share\npassword = rc3-share-only\n' > "$auth")
  if ! smbclient //127.0.0.1/ayusos -A "$auth" -m SMB3 -c "get RC3SMB.txt $work/probe.txt"; then
    rm -f -- "$auth"
    tail -80 "$work/smbd.log" || true
    exit 1
  fi
  rm -- "$auth"
  test "$(sha256sum "$work/probe.txt" | cut -d ' ' -f1)" = d3623042a2a40a84bc0f14ff00c6b6713b8846460d4e00b6b90147d8af3034f4
  echo RC3_SYNTHETIC_LAB_SMB_LOOPBACK_READY
  ;;
stop)
  if [ -f "$work/run/smbd.pid" ]; then
    pid=$(sudo cat "$work/run/smbd.pid")
    if [[ "$pid" =~ ^[0-9]+$ ]] && sudo test -r "/proc/$pid/cmdline"; then
      if sudo cat "/proc/$pid/cmdline" | tr '\0' ' ' | grep -Fq "$work/smb.conf"; then
        # Never signal a daemon in the runner shell process group.
        pgid=$(ps -o pgid= -p "$pid" | tr -d " ")
        shellpgid=$(ps -o pgid= -p "$$" | tr -d " ")
        if [ -n "$pgid" ] && [ "$pgid" != "$shellpgid" ]; then sudo kill "$pid" || true; fi
      fi
    fi
  fi
  ;;
*) exit 2 ;;
esac
