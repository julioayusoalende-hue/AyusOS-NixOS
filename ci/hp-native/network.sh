#!/bin/bash
# Host runner only: bridge has NO external interface or default route.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
command="${1:?start|stop-simulator|cleanup}"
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
   cat > "$WORK/simulator.sh" <<'SIM'
#!/bin/bash
set -euo pipefail
work="$1"
mount -t tmpfs -o mode=755 tmpfs /run
mkdir -p /run/dbus /run/avahi-daemon "$work/spool"
dbus-daemon --system --fork
avahi-daemon --no-drop-root --no-chroot --no-rlimits -f "$work/avahi.conf" >"$work/avahi.log" 2>&1 &
avpid=$!
for i in $(seq 1 40); do test -S /run/avahi-daemon/socket && break; kill -0 "$avpid"; sleep 1; done
test -S /run/avahi-daemon/socket
ippeveprinter -d "$work/spool" -p 8631 -n hp-lab-printer.local -k 'AyusOS-Lab-IPP' > "$work/ipp.log" 2>&1 &
ippid=$!
for i in $(seq 1 40); do
  kill -0 "$ippid"
  if avahi-browse -rtp _ipp._tcp | grep -F 'AyusOS-Lab-IPP' >"$work/simulator-discovery.txt"; then
    touch "$work/READY"; break
  fi
  sleep 1
done
test -e "$work/READY"
wait "$ippid"
SIM
   sudo ip netns exec "$NS" unshare --mount --propagation private bash "$WORK/simulator.sh" "$WORK" >"$WORK/simulator.log" 2>&1 &
   process=$!
   printf '%s\n' "$process" >"$WORK/pid"
   for i in $(seq 1 60); do
      if [ -f "$WORK/READY" ]; then echo "HP_SIMULATOR_READY_ISOLATED"; exit 0; fi
      if ! kill -0 "$process" 2>/dev/null; then break; fi
      sleep 2
   done
   cat "$WORK/"*.log || true
   echo "Simulator could not advertise in isolated namespace" >&2
   exit 1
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
