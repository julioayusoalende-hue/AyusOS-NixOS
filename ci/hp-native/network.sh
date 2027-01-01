#!/bin/bash
# Host runner only: bridge has NO external interface or default route.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
command="${1:?start|verify|stop-simulator|cleanup}"
BR=hp-lab-br
TAP=hp-lab-tap
NS=hp-lab-sim
VETH=hp-lab-veth
PEER=hp-sim0
WORK="${RUNNER_TEMP:?}/hp-lab-network"
case "$command" in
 start)
   test ! -e "$WORK"
   if ip link show "$BR" >/dev/null 2>&1 || ip link show "$TAP" >/dev/null 2>&1 || ip link show "$VETH" >/dev/null 2>&1 || ip netns list | grep -qw "$NS"; then
      echo "Unexpected preexisting resources; refusing"; exit 1
   fi
   mkdir "$WORK"
   sudo ip link add "$BR" type bridge
   touch "$WORK/owns-bridge"
   sudo ip link set "$BR" up
   # No host address on the bridge.
   sudo sysctl -w "net.ipv6.conf.$BR.disable_ipv6=1" >/dev/null
   sudo ip tuntap add dev "$TAP" mode tap user "$(id -un)"
   touch "$WORK/owns-tap"
   sudo ip link set "$TAP" master "$BR"
   sudo ip link set "$TAP" up
   sudo ip link add "$VETH" type veth peer name "$PEER"
   touch "$WORK/owns-veth"
   sudo ip link set "$VETH" master "$BR"
   sudo ip link set "$VETH" up
   sudo ip netns add "$NS"
   touch "$WORK/owns-netns"
   sudo ip link set "$PEER" netns "$NS"
   sudo ip netns exec "$NS" ip link set lo up
   sudo ip netns exec "$NS" ip link set "$PEER" up
   sudo ip netns exec "$NS" ip addr add 192.0.2.1/24 dev "$PEER"
   sudo ip netns exec "$NS" ip -6 addr add fd42:aa:2027::1/64 dev "$PEER" nodad
   test -z "$(sudo ip netns exec "$NS" ip route show default)"
   test -z "$(sudo ip netns exec "$NS" ip -6 route show default)"
   test -z "$(ip -o addr show dev "$BR" scope global)"
   bridge link | grep -F "$BR"
   # Separate mount namespace and /run: no host D-Bus or Avahi publication.
   cat > "$WORK/avahi.conf" <<'CONF'
[server]
host-name=hp-lab-printer
domain-name=local
use-ipv4=yes
use-ipv6=yes
allow-interfaces=hp-sim0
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
CONF
   # Local files only; no external resolver is configured. The bind mounts
   # below occur inside private namespaces, never modify host /etc.
   cat > "$WORK/hosts" <<'HOSTS'
127.0.0.1 localhost
::1 localhost ip6-localhost
192.0.2.1 hp-lab-printer.local hp-lab-printer
fd42:aa:2027::1 hp-lab-printer.local hp-lab-printer
HOSTS
   cat > "$WORK/resolv.conf" <<'RESOLV'
nameserver 127.0.0.1
options attempts:1 timeout:1
RESOLV
   cat > "$WORK/simulator.sh" <<'SIM'
#!/bin/bash
set -euo pipefail
work="$1"
# Resolve any Ubuntu /etc/resolv.conf symlink BEFORE hiding host /run.
resolv_target=$(readlink -m /etc/resolv.conf)
mount -t tmpfs -o mode=755 tmpfs /run
mkdir -p /run/dbus /run/avahi-daemon "$work/spool" "$work/spool-manual"
case "$resolv_target" in
 /run/*) mkdir -p "$(dirname "$resolv_target")"; cp "$work/resolv.conf" "$resolv_target";;
 *) test -f "$resolv_target"; mount --bind "$work/resolv.conf" "$resolv_target";;
esac
mount --bind "$work/hosts" /etc/hosts
cmp "$work/hosts" /etc/hosts
cmp "$work/resolv.conf" /etc/resolv.conf
hostname hp-lab-printer
test -z "$(ip route show default)"
test -z "$(ip -6 route show default)"
test "$(ip -o link show | wc -l)" -eq 2
getent ahostsv4 hp-lab-printer.local | grep -F 192.0.2.1
getent ahostsv6 hp-lab-printer.local | grep -F fd42:aa:2027::1
echo "HP_SIM_PRIVATE_HOSTS_RESOLV_DUALSTACK_NO_DEFAULT"
dbus-daemon --system --fork
test -S /run/dbus/system_bus_socket
dbus-send --system --print-reply --dest=org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus.ListNames >/dev/null
echo "HP_SIM_PRIVATE_DBUS_PASS"
avahi-daemon --no-drop-root --no-chroot --no-rlimits -f "$work/avahi.conf" >"$work/avahi.log" 2>&1 &
avpid=$!
for i in $(seq 1 40); do test -S /run/avahi-daemon/socket && break; kill -0 "$avpid"; sleep 1; done
test -S /run/avahi-daemon/socket
# CUPS -n is a bind hostname passed to httpAddrGetList. Do NOT pass it:
# default obtains Avahi hostname and binds AF_INET/AF_INET6 in THIS isolated
# two-interface namespace. Both addresses were verified above; no uplink.
avahi_ready=0
for i in $(seq 1 10); do
  if timeout 5 avahi-resolve-host-name -4 hp-lab-printer.local | grep -F 192.0.2.1 &&
     timeout 5 avahi-resolve-host-name -6 hp-lab-printer.local | grep -Ei 'fd42:aa:2027::1|fe80:'; then
    echo "HP_SIM_AVAHI_READY"; avahi_ready=1; break
  fi
  sleep 1
done
test "$avahi_ready" -eq 1
ippeveprinter -d "$work/spool" -p 8631 -k 'AyusOS-Lab-IPP' > "$work/ipp.log" 2>&1 &
ippid=$!
ippeveprinter -d "$work/spool-manual" -p 8632 -r off -k 'AyusOS-Lab-Manual' > "$work/ipp-manual.log" 2>&1 &
manualid=$!
for i in $(seq 1 30); do
  if ! kill -0 "$ippid"; then cat "$work/ipp.log"; exit 1; fi
  if timeout 8 avahi-browse -rtp _ipp._tcp >"$work/simulator-discovery.txt" &&
     grep -E '^=.*;IPv4;AyusOS-Lab-IPP;' "$work/simulator-discovery.txt" &&
     grep -E '^=.*;IPv6;AyusOS-Lab-IPP;' "$work/simulator-discovery.txt"; then
    break
  fi
  sleep 1
done
grep -E '^=.*;IPv4;AyusOS-Lab-IPP;' "$work/simulator-discovery.txt"
grep -E '^=.*;IPv6;AyusOS-Lab-IPP;' "$work/simulator-discovery.txt"
ss -H -4 -ltn 'sport = :8631' | grep -E ':8631([[:space:]]|$)'
ss -H -6 -ltn 'sport = :8631' | grep -E ':8631([[:space:]]|$)'
ipptest=/usr/share/cups/ipptool/get-printer-attributes.test
test -f "$ipptest"
kill -0 "$manualid"
! grep -F AyusOS-Lab-Manual "$work/simulator-discovery.txt"
timeout 20 ipptool -tv ipp://192.0.2.1:8632/ipp/print "$ipptest" >"$work/preflight-manual.txt"
timeout 20 ipptool -tv ipp://192.0.2.1:8631/ipp/print "$ipptest" >"$work/preflight-ipp4.txt"
timeout 20 ipptool -tv 'ipp://[fd42:aa:2027::1]:8631/ipp/print' "$ipptest" >"$work/preflight-ipp6.txt"
echo "HP_SIM_ACTUAL_LISTEN_IPP_QUERY_AND_DNSSD_DUALSTACK_PASS"
echo "HP_SIM_MANUAL_NO_ADVERTISEMENT_IPP_PASS"
touch "$work/READY"
wait -n "$ippid" "$manualid"
SIM
   nohup sudo ip netns exec "$NS" unshare --mount --uts --propagation private bash "$WORK/simulator.sh" "$WORK" </dev/null >"$WORK/simulator.log" 2>&1 &
   process=$!
   printf '%s\n' "$process" >"$WORK/pid"
   for i in $(seq 1 240); do
      if [ -f "$WORK/READY" ]; then
        cat "$WORK/simulator.log"
        echo "HP_SIMULATOR_READY_ISOLATED"
        exit 0
      fi
      if ! kill -0 "$process" 2>/dev/null; then break; fi
      sleep 2
   done
   cat "$WORK/"*.log || true
   echo "Simulator could not advertise in isolated namespace" >&2
   exit 1
   ;;
 verify)
   # Between CI steps: never restart. If runner killed background jobs, stop.
   test -f "$WORK/READY"
   grep -F 'HP_SIM_ACTUAL_LISTEN_IPP_QUERY_AND_DNSSD_DUALSTACK_PASS' "$WORK/simulator.log"
   test -n "$(sudo ip netns pids "$NS")"
   sudo ip netns exec "$NS" ss -H -4 -ltn 'sport = :8631' | grep -E ':8631([[:space:]]|$)'
   sudo ip netns exec "$NS" ss -H -6 -ltn 'sport = :8631' | grep -E ':8631([[:space:]]|$)'
   sudo ip netns exec "$NS" ss -H -4 -ltn 'sport = :8632' | grep -E ':8632([[:space:]]|$)'
   test -z "$(sudo ip netns exec "$NS" ip route show default)"
   test -z "$(sudo ip netns exec "$NS" ip -6 route show default)"
   echo "HP_SIM_PERSISTED_VERIFIED_BEFORE_VM"
   ;;
 verify-jobs)
   # Independent simulator retained documents, NOT only a local queue status.
   for dir in "$WORK/spool" "$WORK/spool-manual"; do
     sudo find "$dir" -maxdepth 1 -type f -size +0c -print -quit | grep -q .
   done
   cat > "$WORK/completed.test" <<'TEST'
{
  NAME "Confirm remote completed test job"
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
TEST
   sudo ip netns exec "$NS" ipptool -tv -d job=lab-discovered-confirmed ipp://192.0.2.1:8631/ipp/print "$WORK/completed.test"
   sudo ip netns exec "$NS" ipptool -tv -d job=lab-manual-confirmed ipp://192.0.2.1:8632/ipp/print "$WORK/completed.test"
   echo LAB_SIMULATOR_BOTH_JOBS_COMPLETED_AND_RETAINED
   ;;
 stop-simulator)
   # Kill ONLY processes in the dedicated, newly created namespace. Keep
   # veth and isolated bridge for subsequent synthetic raw packet checks.
   test -d "$WORK"
   pids=$(sudo ip netns pids "$NS")
   if [ -n "$pids" ]; then sudo kill $pids || true; fi
   for i in $(seq 1 10); do [ -z "$(sudo ip netns pids "$NS")" ] && break; sleep 1; done
   test -z "$(sudo ip netns pids "$NS")"
   echo "HP_SIMULATOR_STOPPED_FOR_PACKET_COUNTERS"
   ;;
 cleanup)
   # Ephemeral runner only; named resources exclusively created above.
   if [ -f "$WORK/owns-netns" ] && sudo ip netns list | grep -qw "$NS"; then
     pids=$(sudo ip netns pids "$NS")
     [ -z "$pids" ] || sudo kill $pids || true
     sudo ip netns del "$NS" || true
   fi
   if [ -f "$WORK/owns-veth" ]; then sudo ip link del "$VETH" 2>/dev/null || true; fi
   if [ -f "$WORK/owns-tap" ]; then sudo ip link del "$TAP" 2>/dev/null || true; fi
   if [ -f "$WORK/owns-bridge" ]; then sudo ip link del "$BR" 2>/dev/null || true; fi
   ;;
 *) exit 2;;
esac
