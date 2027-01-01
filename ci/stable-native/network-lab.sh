#!/bin/bash
# Disposable hosted runner only; no external interface in lab namespace.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
w="${RUNNER_TEMP:?}/ayusos-native-network"
br=aynat-br; tap=aynat-tap; ns=aynat-sim; peer=aynat-peer; veth=aynat-veth
case "${1:?start|uuid|verify-printed|cleanup}" in
start)
  test ! -e "$w"
  for i in "$br" "$tap" "$veth"; do if ip link show "$i" >/dev/null 2>&1; then exit 1; fi; done
  if ip netns list | grep -qw "$ns" || getent passwd rc3share >/dev/null; then exit 1; fi
  mkdir -m700 "$w"
  sudo useradd --system --no-create-home --shell /usr/sbin/nologin rc3share; touch "$w/own-user"
  sudo ip link add "$br" type bridge; touch "$w/own-br"
  sudo ip link set "$br" up
  sudo sysctl -w "net.ipv6.conf.$br.disable_ipv6=1" >/dev/null
  sudo ip tuntap add dev "$tap" mode tap user "$(id -un)"; touch "$w/own-tap"
  sudo ip link set "$tap" master "$br"; sudo ip link set "$tap" up
  sudo ip link add "$veth" type veth peer name "$peer"; touch "$w/own-veth"
  sudo ip link set "$veth" master "$br"; sudo ip link set "$veth" up
  sudo ip netns add "$ns"; touch "$w/own-ns"
  sudo ip link set "$peer" netns "$ns"
  sudo ip netns exec "$ns" ip link set lo up
  sudo ip netns exec "$ns" ip link set "$peer" up
  sudo ip netns exec "$ns" ip addr add 192.0.2.1/24 dev "$peer"
  sudo ip netns exec "$ns" ip -6 addr add fd42:aa:2027::1/64 dev "$peer" nodad
  test -z "$(sudo ip netns exec "$ns" ip route show default)"
  test -z "$(sudo ip netns exec "$ns" ip -6 route show default)"
  test -z "$(ip -o addr show dev "$br" scope global)"
  mkdir -m755 "$w/share" "$w/advertised" "$w/manual" "$w/smb-private" "$w/smb-state" "$w/smb-cache" "$w/smb-lock" "$w/smb-pid"
  chmod 711 "$w"
  printf 'AyusOS RC3 authenticated SMB fixture\n' > "$w/share/RC3SMB.txt"
  test "$(sha256sum "$w/share/RC3SMB.txt" | cut -d' ' -f1)" = d3623042a2a40a84bc0f14ff00c6b6713b8846460d4e00b6b90147d8af3034f4
  cat > "$w/smb.conf" <<EOF
[global]
 workgroup = WORKGROUP
 server role = standalone server
 security = user
 map to guest = Never
 server min protocol = SMB2
 interfaces = $peer
 bind interfaces only = yes
 smb ports = 445
 disable netbios = yes
 private dir = $w/smb-private
 state directory = $w/smb-state
 cache directory = $w/smb-cache
 lock directory = $w/smb-lock
 pid directory = $w/smb-pid
 log file = $w/smb.log
 passdb backend = tdbsam
[ayusos]
 path = $w/share
 browseable = yes
 read only = yes
 guest ok = no
 valid users = rc3share
 force user = $(id -un)
 follow symlinks = no
 wide links = no
EOF
  cat > "$w/avahi.conf" <<'EOF'
[server]
host-name=printer
domain-name=local
use-ipv4=yes
use-ipv6=yes
allow-interfaces=aynat-peer
[wide-area]
enable-wide-area=no
[publish]
disable-publishing=no
disable-user-service-publishing=no
publish-addresses=yes
publish-hinfo=no
publish-workstation=no
publish-domain=no
[reflector]
enable-reflector=no
EOF
  printf '127.0.0.1 localhost\n::1 localhost ip6-localhost\n192.0.2.1 printer.local printer\nfd42:aa:2027::1 printer.local printer\n' > "$w/hosts"
  printf 'nameserver 127.0.0.1\noptions attempts:1 timeout:1\n' > "$w/resolv.conf"
  cat > "$w/health.test" <<'EOF'
{
 NAME "Synthetic printer health"
 OPERATION Get-Printer-Attributes
 GROUP operation-attributes-tag
 ATTR charset attributes-charset utf-8
 ATTR language attributes-natural-language en
 ATTR uri printer-uri $uri
 ATTR keyword requested-attributes printer-uuid,printer-make-and-model,document-format-supported
 STATUS successful-ok
 EXPECT printer-uuid
 EXPECT document-format-supported
 EXPECT printer-make-and-model
}
EOF
  cat > "$w/completed.test" <<'EOF'
{
 NAME "Actual remote completed synthetic job"
 OPERATION Get-Jobs
 GROUP operation-attributes-tag
 ATTR charset attributes-charset utf-8
 ATTR language attributes-natural-language en
 ATTR uri printer-uri $uri
 ATTR keyword which-jobs completed
 ATTR keyword requested-attributes job-name,job-id,job-state
 STATUS successful-ok
 EXPECT job-name WITH-VALUE $job
 EXPECT job-state WITH-VALUE 9
}
EOF
  nohup sudo ip netns exec "$ns" unshare --mount --uts --propagation private bash "$(realpath "$(dirname "$0")/network-server.sh")" "$w" >"$w/server.log" 2>&1 </dev/null &
  pid=$!
  for i in $(seq 1 180); do if test -f "$w/READY"; then cat "$w/server.log"; echo NATIVE_ISOLATED_PRINTER_SMB_SERVER_READY; exit 0; fi; kill -0 "$pid" || break; sleep 2; done
  cat "$w/server.log"; exit 1;;
verify-printed)
  test -f "$w/READY"
  for spec in '8631:lab-discovered:advertised' '8632:lab-manual:manual'; do
    IFS=: read -r port queue folder <<< "$spec"
    timeout 90 sudo ip netns exec "$ns" ipptool -tv -d "job=$queue-confirmed" "ipp://192.0.2.1:$port/ipp/print" "$w/completed.test"
    sudo find "$w/$folder" -maxdepth 1 -type f -size +0c -print -quit | grep -q .
  done
  echo NATIVE_ACTUAL_REMOTE_TWO_PRINT_JOBS_COMPLETED_PASS;;
uuid)
  test -f "$w/READY"; sudo cat "$w/uuid";;
inbound)
  test -f "$w/READY"
  if sudo ip netns exec "$ns" curl --fail --connect-timeout 2 --max-time 4 http://192.0.2.2:631/ >/dev/null 2>&1; then echo 'CUPS unexpectedly accessible'; exit 1; fi
  if sudo ip netns exec "$ns" timeout 4 smbclient '//192.0.2.2/ayusos' -N -c ls >/dev/null 2>&1; then echo 'SMB unexpectedly accessible'; exit 1; fi
  echo NATIVE_ISOLATED_REMOTE_CLIENT_CANNOT_REACH_CUPS_SMB_SERVERS;;
stop-services)
  test -f "$w/own-ns"; test -f "$w/READY"
  pids=$(sudo ip netns pids "$ns"); test -n "$pids"
  sudo kill $pids || true
  for i in $(seq 1 10); do [ -z "$(sudo ip netns pids "$ns")" ] && break; sleep 1; done
  test -z "$(sudo ip netns pids "$ns")"
  sudo ip netns exec "$ns" ip addr add 192.0.2.250/24 dev "$peer"
  sudo ip netns exec "$ns" ip -6 addr add fd42:aa:2027::250/64 dev "$peer" nodad;;
packet)
  test -f "$w/own-ns"; test -f "$w/READY"
  case "$2" in 4|6);; *) exit 2;; esac
  case "$3" in 64|255);; *) exit 2;; esac
  sudo ip netns exec "$ns" python3 - "$2" "$3" <<'PY2'
import socket,sys
family,ttl=map(int,sys.argv[1:])
fam=socket.AF_INET if family==4 else socket.AF_INET6
proto=socket.IPPROTO_IP if family==4 else socket.IPPROTO_IPV6
opt=socket.IP_TTL if family==4 else socket.IPV6_UNICAST_HOPS
src,dst=('192.0.2.250','192.0.2.2') if family==4 else ('fd42:aa:2027::250','fd42:aa:2027::2')
with socket.socket(fam,socket.SOCK_DGRAM) as s:
    s.setsockopt(proto,opt,ttl);s.bind((src,5353))
    for _ in range(3):s.sendto(b'ayusos-synthetic-filter-only',(dst,5353))
PY2
  ;;
cleanup)
  if test -f "$w/own-ns" && ip netns list | grep -qw "$ns"; then pids=$(sudo ip netns pids "$ns"); [ -z "$pids" ] || sudo kill $pids || true; sudo ip netns del "$ns" || true; fi
  for spec in "own-veth:$veth" "own-tap:$tap" "own-br:$br"; do IFS=: read -r marker name <<< "$spec"; if test -f "$w/$marker"; then sudo ip link del "$name" 2>/dev/null || true; fi; done
  if test -f "$w/own-user"; then sudo userdel rc3share; fi;;
*) exit 2;;
esac
