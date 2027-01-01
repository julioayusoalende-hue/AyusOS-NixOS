#!/bin/bash
# Actual installed guest only, synthetic isolated TAP.
set -euo pipefail
ed="$1" phase="$2"
case "$ed" in kde|xfce);; *) exit 2;; esac
test "$(id -u)" = 0
case "$(systemd-detect-virt)" in kvm|qemu);; *) exit 1;; esac
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$ed-main")" = /dev/vda
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$ed-bak")" = /dev/vdb
test ! -e /etc/ayusos/live
if [ "$phase" = counters ]; then
  case "$3" in 4) util=iptables-save; key=--ttl-eq;; 6) util=ip6tables-save; key=--hl-eq;; *) exit 2;; esac
  "$util" -c | awk -v key="$key" '
    $0 ~ /-A nixos-fw / && index($0,key " 255")>0 && $0 ~ /--sport 5353/ && $0 ~ /--dport 5353/ && $0 ~ /-j nixos-fw-accept/ { a=$1; n++ }
    $0 ~ /-A nixos-fw -j nixos-fw-log-refuse$/ { b=$1; m++ }
    END{if(n!=1 || m!=1)exit 1;sub(/^\[/,"",a);sub(/:.*/,"",a);sub(/^\[/,"",b);sub(/:.*/,"",b);printf "NATIVE_FW_COUNTER=%s,%s\n",a,b}'
  exit
fi
if [ "$phase" = preserve ]; then
  lpstat -d | grep -F lab-existing
  lpstat -v lab-existing | grep -F 'ipp://192.0.2.1:8632/ipp/print'
  if ss -H -ltn | grep -Eq ':445([[:space:]]|$)'; then exit 1; fi
  ss -H -ltn | awk '$4 ~ /:631$/ {seen++; if($4!="127.0.0.1:631" && $4!="[::1]:631") bad=1} END{exit !(seen>0 && !bad)}'
  systemctl is-active --quiet firewall.service
  echo NATIVE_EXISTING_PRINTER_QUEUE_AND_LOCAL_FIREWALL_PRESERVED
  exit
fi
if [ "$phase" = cleanup ]; then
  lpadmin -x lab-discovered; lpadmin -x lab-manual
  lpstat -v lab-existing | grep -F 'ipp://192.0.2.1:8632/ipp/print'
  lpstat -d | grep -F lab-existing
  exit
fi
case "$phase" in discover|setup-only) ;; *) exit 2;; esac
iface=
for p in /sys/class/net/*; do if [ "$(cat "$p/address")" = 52:54:00:ab:cd:02 ]; then iface="${p##*/}"; fi; done
test -n "$iface"
nmcli device set "$iface" managed no
ip link set "$iface" up
ip addr replace 192.0.2.2/24 dev "$iface"
ip -6 addr replace fd42:aa:2027::2/64 dev "$iface" nodad
test -z "$(ip route show default dev "$iface")"; test -z "$(ip -6 route show default dev "$iface")"
if [ "$phase" = setup-only ]; then
  systemctl is-active --quiet firewall.service
  echo NATIVE_ISOLATED_SMB_TAP_CONFIGURED
  exit
fi
uuid="$3"; [[ "$uuid" =~ ^[0-9a-fA-F-]{36}$ ]]
systemctl is-active --quiet firewall.service
systemctl is-active --quiet avahi-daemon.service
lpstat -r
ss -H -ltn | awk '$4 ~ /:631$/ {seen++; if($4!="127.0.0.1:631" && $4!="[::1]:631") bad=1} END{exit !(seen>0 && !bad)}'
if ss -H -ltn | grep -Eq ':445([[:space:]]|$)'; then exit 1; fi
if ss -H -lun | grep -Eq ':427([[:space:]]|$)'; then exit 1; fi
if systemctl is-active --quiet cups-browsed.service; then exit 1; fi
if systemctl is-active --quiet saned.socket; then exit 1; fi
# Explicit existing queue/default is synthetic; verify persistence after update.
for q in lab-existing lab-discovered lab-manual; do if lpstat -v "$q" 2>/dev/null; then exit 1; fi; done
lpadmin -p lab-existing -E -v 'ipp://192.0.2.1:8632/ipp/print' -m everywhere -o printer-is-shared=false
lpadmin -d lab-existing
for i in $(seq 1 5); do
  if timeout 20 avahi-browse -rtp _ipp._tcp >/tmp/ayusos-native-printers && grep -Eq '^=.*;IPv4;AyusOSGenericIPP;' /tmp/ayusos-native-printers && grep -Eq '^=.*;IPv6;AyusOSGenericIPP;' /tmp/ayusos-native-printers; then break; fi
  sleep 2
done
grep -E '^=.*;IPv4;AyusOSGenericIPP;' /tmp/ayusos-native-printers
grep -E '^=.*;IPv6;AyusOSGenericIPP;' /tmp/ayusos-native-printers
if grep -F AyusOSGenericManual /tmp/ayusos-native-printers; then exit 1; fi
getent ahostsv4 printer.local | grep -F 192.0.2.1
getent ahostsv6 printer.local | grep -Ei 'fd42:aa:2027::1|fe80:'
for i in $(seq 1 5); do
  if timeout 30 lpinfo -v >/tmp/ayusos-native-lpinfo && grep -Eiq 'dnssd://.*AyusOSGenericIPP' /tmp/ayusos-native-lpinfo; then break; fi
  sleep 3
done
if grep -F AyusOSGenericManual /tmp/ayusos-native-lpinfo; then exit 1; fi
if lpstat -p | grep -F AyusOSGenericIPP; then exit 1; fi
p=$(nix-store -qR /run/current-system | grep -E '/[^/]+-python3-[0-9]+\.[0-9]+\.[0-9]+$' | while read -r p; do if test -x "$p/bin/python3"; then echo "$p/bin/python3"; break; fi; done)
test -x "$p"
uri=$("$p" - "$uuid" <<'PY'
import sys
from urllib.parse import urlsplit,parse_qs
found=[]
for line in open('/tmp/ayusos-native-lpinfo'):
    fields=line.strip().split(maxsplit=1)
    if len(fields)!=2 or fields[0]!='network':continue
    u=urlsplit(fields[1])
    if u.scheme=='dnssd' and u.netloc.rstrip('.').casefold()=='ayusosgenericipp._ipp._tcp.local' and u.path=='/' and parse_qs(u.query).get('uuid')==[sys.argv[1]]:found.append(fields[1])
assert len(found)==1,found
print(found[0])
PY
)
printf 'NATIVE_ACTUAL_DISCOVERED_CUPS_URI %s\n' "$uri"
lpadmin -p lab-discovered -E -v "$uri" -m everywhere -o printer-is-shared=false
lpadmin -p lab-manual -E -v 'ipp://192.0.2.1:8632/ipp/print' -m everywhere -o printer-is-shared=false
for q in lab-discovered lab-manual; do
  printf 'AyusOS native fixture %s\n' "$q" > /tmp/ayusos-test-page
  lp -d "$q" -t "$q-confirmed" /tmp/ayusos-test-page
  timeout 120 bash -c 'until lpstat -W completed -o "$1" | grep -F "$1-"; do sleep 3; done' bash "$q"
done
lpstat -d | grep -F lab-existing
echo NATIVE_INSTALLED_DUAL_STACK_DISCOVERY_AND_TWO_LOCAL_COMPLETED_PRINTS_PASS
