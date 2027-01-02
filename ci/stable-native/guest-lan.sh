#!/bin/bash
# Disposable installed guest only; no HOST network or external server.
set -Eeuo pipefail
# No host entry point: only actual installed disposable KVM guest and RO
# tools CD with exact synthetic disk serial identities.
ed=${1:?edition}; shift
case "$ed" in kde|xfce) ;; *) exit 2;; esac
test "$(id -u)" = 0
case "$(systemd-detect-virt)" in kvm|qemu) ;; *) exit 2;; esac
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$ed-main")" = /dev/vda
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$ed-bak")" = /dev/vdb
test ! -e /etc/ayusos/live
findmnt -no OPTIONS /mnt/guest | grep -qw ro
test "$(id -un "$(id -u rc3test)")" = rc3test
w=/var/lib/ayusos/native-lan-disposable
ns=aynat-sim; peer=aynat-peer; veth=aynat-veth
# Use only executable bins from actual running system closure. No extra
# server packages installed, no Nix cloud build/retrieval in this test.
# If any capability missing, report LAN pending, never claim a pass.
closure=$(nix-store -qR /run/current-system)
for program in ip nmcli unshare setsid mount hostname ss dbus-daemon avahi-daemon busctl ippeveprinter avahi-publish-service avahi-browse ipptool smbd smbpasswd smbclient curl python3; do
  if ! command -v "$program" >/dev/null; then
    found=""
    while read -r store; do
      for d in "$store/bin" "$store/sbin"; do
        if test -x "$d/$program"; then found="$d"; break; fi
      done
      test -z "$found" || break
    done <<< "$closure"
    if test -z "$found"; then echo "NATIVE_GUEST_LAN_PENDING_CLOSURE_TOOL $program"; exit 4; fi
    PATH="$PATH:$found"
  fi
done
export PATH
case "${1:?start|uuid|verify-printed|cleanup}" in
start)
  test ! -e "$w"
  for i in "$peer" "$veth"; do if ip link show "$i" >/dev/null 2>&1; then exit 1; fi; done
  if ip netns list | grep -qw "$ns"; then exit 1; fi
  mkdir -m700 "$w"
  ip -4 route show default > "$w/route4-before"
  ip -6 route show default > "$w/route6-before"
  ip link add "$veth" type veth peer name "$peer"; touch "$w/own-veth"
  ip link set "$veth" address 52:54:00:ab:cd:02
  nmcli device set "$veth" managed no
  ip netns add "$ns"; touch "$w/own-ns"
  ip link set "$peer" netns "$ns"
  ip netns exec "$ns" ip link set lo up
  ip netns exec "$ns" ip link set "$peer" up
  ip netns exec "$ns" ip addr add 192.0.2.1/24 dev "$peer"
  ip netns exec "$ns" ip -6 addr add fd42:aa:2027::1/64 dev "$peer" nodad
  ip link set "$veth" up
  test -z "$(ip netns exec "$ns" ip route show default)"
  test -z "$(ip netns exec "$ns" ip -6 route show default)"
  test "$(ip netns exec "$ns" ip -o link show | wc -l)" = 2
  test -z "$(ip route show default dev "$veth")"
  test -z "$(ip -6 route show default dev "$veth")"
  ip -j link show dev "$veth" | python3 -c 'import json,sys;r=json.load(sys.stdin);assert len(r)==1 and r[0]["ifname"]=="aynat-veth" and r[0]["address"]=="52:54:00:ab:cd:02" and "UP" in r[0]["flags"] and "LOWER_UP" in r[0]["flags"] and not r[0].get("master")'
  ip netns exec "$ns" ip -j link show dev "$peer" | python3 -c 'import json,sys;r=json.load(sys.stdin);assert len(r)==1 and r[0]["ifname"]=="aynat-peer" and "UP" in r[0]["flags"] and "LOWER_UP" in r[0]["flags"] and not r[0].get("master")'
  if ip netns exec "$ns" ip -4 route get 198.51.100.1 >/dev/null 2>&1; then exit 1; fi
  if ip netns exec "$ns" ip -6 route get 2001:db8:ffff::1 >/dev/null 2>&1; then exit 1; fi
  cmp "$w/route4-before" <(ip -4 route show default)
  cmp "$w/route6-before" <(ip -6 route show default)
  echo NATIVE_GUEST_LAN_VETH_AND_NO_OUTBOUND_ROUTE_PASS
  mkdir -m755 "$w/share" "$w/advertised" "$w/manual" "$w/smb-private" "$w/smb-state" "$w/smb-cache" "$w/smb-lock" "$w/smb-pid"
  chmod 711 "$w"
  printf 'AyusOS RC3 authenticated SMB fixture\n' > "$w/share/RC3SMB.txt"
  test "$(sha256sum "$w/share/RC3SMB.txt" | cut -d' ' -f1)" = d3623042a2a40a84bc0f14ff00c6b6713b8846460d4e00b6b90147d8af3034f4
  printf "rc3test = rc3share\n" > "$w/username.map"
  chmod 600 "$w/username.map"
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
 username map = $w/username.map
[ayusos]
 path = $w/share
 browseable = yes
 read only = yes
 guest ok = no
 valid users = rc3test
 force user = rc3test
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
  # Separate session/process group from the serial control agent; Samba shutdown
  # may signal its process group. Never share that group.
  nohup setsid --wait ip netns exec "$ns" unshare --mount --uts --propagation private bash "$(realpath "$(dirname "$0")/guest-lan-server.sh")" "$w" >"$w/server.log" 2>&1 </dev/null &
  pid=$!
  for i in $(seq 1 180); do if test -f "$w/READY"; then cat "$w/server.log"; echo NATIVE_ISOLATED_PRINTER_SMB_SERVER_READY; exit 0; fi; kill -0 "$pid" || break; sleep 2; done
  cat "$w/server.log"; exit 1;;
verify-printed)
  test -f "$w/READY"
  for spec in '8631:lab-discovered:advertised' '8632:lab-manual:manual'; do
    IFS=: read -r port queue folder <<< "$spec"
    timeout 90 ip netns exec "$ns" ipptool -tv -d "job=$queue-confirmed" "ipp://192.0.2.1:$port/ipp/print" "$w/completed.test"
    find "$w/$folder" -maxdepth 1 -type f -size +0c -print -quit | grep -q .
  done
  echo NATIVE_ACTUAL_REMOTE_TWO_PRINT_JOBS_COMPLETED_PASS;;
uuid)
  test -f "$w/READY"; cat "$w/uuid";;
inbound)
  test -f "$w/READY"
  # A failed HTTP status or rejected SMB authentication is insufficient.
  # Probe actual TCP connectivity from the isolated peer, both IP families.
  ip netns exec "$ns" python3 - <<'PYIN'
import socket
for host in ('192.0.2.2','fd42:aa:2027::2'):
    for port in (631,445):
        try:
            s=socket.create_connection((host,port),timeout=3)
        except (ConnectionRefusedError,TimeoutError):
            print('NATIVE_REMOTE_TCP_CLOSED_OR_FILTERED',host,port)
        else:
            s.close()
            raise SystemExit('unexpected remote TCP connectivity')
PYIN
  echo NATIVE_ISOLATED_REMOTE_CLIENT_CANNOT_REACH_CUPS_SMB_SERVERS;;
stop-services)
  test -f "$w/own-ns"; test -f "$w/READY"
  # Only the owned, isolated network namespace may be signalled.
  test "$(ip netns exec "$ns" readlink /proc/self/ns/net)" != "$(readlink /proc/self/ns/net)"
  pids=$(ip netns pids "$ns"); test -n "$pids"
  echo NATIVE_PRIVATE_STOP_BEGIN
  kill $pids || true
  for i in $(seq 1 10); do [ -z "$(ip netns pids "$ns")" ] && break; sleep 1; done
  test -z "$(ip netns pids "$ns")"
  echo NATIVE_PRIVATE_STOP_COMPLETE
  ip netns exec "$ns" ip addr add 192.0.2.250/24 dev "$peer"
  ip netns exec "$ns" ip -6 addr add fd42:aa:2027::250/64 dev "$peer" nodad;;
packet)
  test -f "$w/own-ns"; test -f "$w/READY"
  case "$2" in 4|6);; *) exit 2;; esac
  case "$3" in 64|255);; *) exit 2;; esac
  ip netns exec "$ns" python3 - "$2" "$3" <<'PY2'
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
  if test -f "$w/own-ns" && ip netns list | grep -qw "$ns"; then
    test "$(ip netns exec "$ns" readlink /proc/self/ns/net)" != "$(readlink /proc/self/ns/net)"
    pids=$(ip netns pids "$ns")
    if test -n "$pids"; then kill $pids || true; fi
    for _ in $(seq 1 10); do [ -z "$(ip netns pids "$ns")" ] && break; sleep 1; done
    test -z "$(ip netns pids "$ns")"
    ip netns del "$ns"
  fi
  if test -f "$w/own-veth" && ip link show "$veth" >/dev/null 2>&1; then
    test "$(cat "/sys/class/net/$veth/address")" = 52:54:00:ab:cd:02
    ip link del "$veth"
  fi
  if ip netns list | grep -qw "$ns"; then exit 1; fi
  if ip link show "$veth" >/dev/null 2>&1; then exit 1; fi
  if test -f "$w/route4-before" && test -f "$w/route6-before"; then
    cmp "$w/route4-before" <(ip -4 route show default)
    cmp "$w/route6-before" <(ip -6 route show default)
  else
    # No setup was attempted; do not claim actual completed cleanup.
    echo NATIVE_GUEST_LAN_NO_SETUP_NO_CLEANUP_PROOF
    exit 4
  fi
  echo NATIVE_GUEST_LAN_FIXTURE_CLEANUP_PASS;;
*) exit 2;;
esac
