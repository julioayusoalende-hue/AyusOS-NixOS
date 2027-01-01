#!/bin/bash
set -euo pipefail
test "$(id -u)" = 0
test "$(cat /sys/class/block/vda/serial 2>/dev/null || cat /sys/class/block/vda/device/serial)" = "ayusos-rc3-kde-main"
test ! -e /etc/ayusos/live
export PATH=/run/current-system/sw/bin:/run/wrappers/bin:/run/current-system/sw/sbin
case "$1" in
 configure-and-discover)
   iface=
   for p in /sys/class/net/*; do if [ "$(cat "$p/address")" = 52:54:00:ab:cd:02 ]; then iface="${p##*/}"; fi; done
   test -n "$iface"
   nmcli device set "$iface" managed no
   ip link set "$iface" up
   ip addr replace 192.0.2.2/24 dev "$iface"
   ip -6 addr replace fd42:aa:2027::2/64 dev "$iface" nodad
   sleep 3
   systemctl is-active --quiet firewall.service
   systemctl is-active --quiet avahi-daemon.service
   # DNS-SD from real Avahi client. No permanent auto-imported queue.
   timeout 40 avahi-browse -rtp _ipp._tcp | tee /tmp/hp-native-discovery.txt
   grep -F 'AyusOS-Lab-IPP' /tmp/hp-native-discovery.txt
   grep -E '^=.*;IPv4;AyusOS-Lab-IPP;' /tmp/hp-native-discovery.txt
   grep -E '^=.*;IPv6;AyusOS-Lab-IPP;' /tmp/hp-native-discovery.txt
   timeout 20 avahi-resolve-host-name -4 hp-lab-printer.local | grep -F 192.0.2.1
   timeout 20 avahi-resolve-host-name -6 hp-lab-printer.local | grep -Ei 'fd42:aa:2027::1|fe80:'
   timeout 20 getent ahostsv4 hp-lab-printer.local | grep -F 192.0.2.1
   timeout 20 getent ahostsv6 hp-lab-printer.local | grep -Ei 'fd42:aa:2027::1|fe80:'
   timeout 60 lpinfo -v | tee /tmp/hp-native-cups.txt
   grep -Ei 'dnssd://.*AyusOS-Lab-IPP' /tmp/hp-native-cups.txt
   ipptest=$(find -L /run/current-system/sw/share/cups -name get-printer-attributes.test -print -quit)
   test -f "$ipptest"
   timeout 30 ipptool -tv ipp://192.0.2.1:8631/ipp/print "$ipptest"
   if systemctl is-active --quiet cups-browsed.service; then echo 'Unexpected cups-browsed'; exit 1; fi
   if lpstat -p 2>/dev/null | grep -F 'AyusOS-Lab-IPP'; then echo 'Unexpected persistent queue'; exit 1; fi
   # CUPS may bind only IPv4 localhost or both localhost addresses.
   ss -H -ltn | awk '$4 ~ /:631$/ {seen++; if($4!="127.0.0.1:631" && $4!="[::1]:631") bad=1} END{exit !(seen>0 && !bad)}'
   if ss -H -lun | awk '$4 ~ /:427$/ {found=1} END{exit !found}'; then echo 'Unexpected UDP427 listener'; exit 1; fi
   if systemctl is-active --quiet saned.socket; then echo 'Unexpected SANED socket'; exit 1; fi
   printf '%s\n' HP_NATIVE_ACTUAL_AVAHI_IPV4_IPV6_NSS_CUPS_IPP_PASS
   ;;
 counters)
   case "$2" in
     v4-good|v4-bad) cmd=iptables-save; pattern='ttl-eq 255';;
     v6-good|v6-bad) cmd=ip6tables-save; pattern='hl-eq 255';;
     v4-mcast) cmd=iptables-save; pattern='224.0.0.251';;
     v6-mcast) cmd=ip6tables-save; pattern='ff02::fb';;
     *) exit 2;;
   esac
   # Actual kernel counters, not strings from config file.
   "$cmd" -c | awk -v pattern="$pattern" '
    $0 ~ /-A nixos-fw / && index($0,pattern)>0 && $0 ~ /--sport 5353/ && $0 ~ /--dport 5353/ && $0 ~ /-j nixos-fw-accept/ {
      accepted=$1; n++
    }
    $0 ~ /-A nixos-fw -j nixos-fw-log-refuse$/ {refused=$1; m++}
    END {
      if(n!=1 || m!=1) exit 1;
      sub(/^\[/,"",accepted);sub(/:.*/,"",accepted);
      sub(/^\[/,"",refused);sub(/:.*/,"",refused);
      printf "HP_COUNTER=%s,%s\n",accepted,refused
    }'
   ;;
 *) exit 2;;
esac
