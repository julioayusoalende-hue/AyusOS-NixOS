#!/bin/bash
# Run only in newly bound private network/mount/UTS namespace.
set -Eeuo pipefail
w="$1"
phase=namespace-preflight
# Bounded diagnostic from synthetic namespace only; install trap before
# every lookup so even config/path failure is reported.
trap 'rc=$?; if test "$rc" != 0; then echo "NATIVE_PRIVATE_SERVER_FAILURE phase=$phase rc=$rc"; for f in "$w/dbus.log" "$w/avahi.log"; do if test -f "$f"; then tail -c 8192 "$f"; fi; done; fi' EXIT
test "$(id -u)" = 0; test -z "$(ip route show default)"; test -z "$(ip -6 route show default)"
test "$(ip -o link show | wc -l)" = 2
rt=$(readlink -m /etc/resolv.conf)
# /run is about to be private: resolve all command search paths now.
system=$(readlink -f /run/current-system)
case "$system" in /nix/store/*-nixos-system-*) ;; *) exit 2;; esac
closure=$(nix-store -qR "$system")
safe_path=""
IFS=: read -r -a dirs <<< "$PATH"
for d in "${dirs[@]}"; do
  test -n "$d" || continue
  resolved=$(readlink -f "$d") || continue
  case "$resolved" in /nix/store/*/bin|/nix/store/*/sbin) ;; *) continue;; esac
  store="/nix/store/${resolved#/nix/store/}"; store="${store%/*}"
  grep -Fxq "$store" <<< "$closure" || exit 2
  safe_path="${safe_path:+$safe_path:}$resolved"
done
test -n "$safe_path"
export PATH="$safe_path"
hash -r
for p in mount readlink mkdir ln dirname cp cmp hostname dbus-daemon avahi-daemon busctl grep sleep ippeveprinter ss timeout ipptool python3 avahi-publish-service avahi-browse smbpasswd smbd smbclient touch; do
  test -x "$(command -v "$p")" || exit 4
done
mount -t tmpfs -o mode=755 tmpfs /run
# Restore only immutable system closure reference, not any live sockets.
ln -s "$system" /run/current-system
test "$(readlink -f /run/current-system)" = "$system"
echo NATIVE_PRIVATE_RUN_IMMUTABLE_CLOSURE_PATH_PASS
mkdir -p /run/dbus /run/avahi-daemon /run/samba /run/samba/ncalrpc
case "$rt" in /run/*) mkdir -p "$(dirname "$rt")"; cp "$w/resolv.conf" "$rt";; *) mount --bind "$w/resolv.conf" "$rt";; esac
mount --bind "$w/hosts" /etc/hosts
cmp "$w/hosts" /etc/hosts; cmp "$w/resolv.conf" /etc/resolv.conf
hostname printer
# NixOS generates its own D-Bus configuration from the packages in
# services.dbus.packages, including Avahi. Never use an unrelated stock
# config or the actual installed system bus socket.
phase=generated-dbus-policy
config=$(readlink -f /etc/dbus-1/system.conf)
# makeDBusConf produces only system.conf/session.conf. It embeds absolute
# includedir paths of the installed packages, not /etc/dbus-1/system.d.
# Parse the actual config and verify the referenced vendor policy in closure.
policy=$(printf '%s\n' "$closure" | python3 -c '
import pathlib,sys,xml.etree.ElementTree as ET
closure=set(sys.stdin.read().splitlines())
def checked(path):
    p=path.resolve(strict=True)
    parts=p.parts
    assert len(parts)>=5 and parts[:3]==("/", "nix", "store"), str(p)
    assert str(pathlib.Path(*parts[:4])) in closure, str(p)
    return p
cfg=checked(pathlib.Path(sys.argv[1]))
assert cfg.is_file()
root=ET.parse(cfg).getroot()
assert root.tag=="busconfig"
policies=set()
for node in root.findall("includedir"):
    path=pathlib.Path(node.text or "")
    assert path.is_absolute(), str(path)
    if not path.is_dir():continue
    checked(path)
    for name in ("avahi-dbus.conf","org.freedesktop.Avahi.conf"):
        f=path/name
        if not f.is_file():continue
        f=checked(f)
        tree=ET.parse(f).getroot()
        assert tree.tag=="busconfig"
        owns=[x for p in tree.findall("policy") if p.get("user")=="root" for x in p.findall("allow") if x.get("own")=="org.freedesktop.Avahi"]
        assert owns, str(f)
        policies.add(f)
assert len(policies)==1, "Expected one resolved Avahi root-ownership policy, found "+str(len(policies))
print(next(iter(policies)))
' "$config")
test -f "$policy"
echo "NATIVE_PRIVATE_BUS_EXACT_NIXOS_CONFIG_AND_AVAHI_POLICY $policy"
phase=private-bus-start
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/run/dbus/system_bus_socket
test ! -e /run/dbus/system_bus_socket
dbus-daemon --config-file=/etc/dbus-1/system.conf --address="$DBUS_SYSTEM_BUS_ADDRESS" --fork >"$w/dbus.log" 2>&1
test -S /run/dbus/system_bus_socket
busctl --address="$DBUS_SYSTEM_BUS_ADDRESS" call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus NameHasOwner s org.freedesktop.Avahi | grep -qx 'b false'
phase=private-avahi-start
avahi-daemon --no-drop-root --no-chroot --no-rlimits -f "$w/avahi.conf" >"$w/avahi.log" 2>&1 &
avpid=$!
for i in $(seq 1 40); do
  if busctl --address="$DBUS_SYSTEM_BUS_ADDRESS" call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus NameHasOwner s org.freedesktop.Avahi | grep -qx 'b true' &&
     busctl --address="$DBUS_SYSTEM_BUS_ADDRESS" call org.freedesktop.Avahi / org.freedesktop.Avahi.Server GetState 2>/dev/null | grep -qx 'i 2'; then break; fi
  kill -0 "$avpid" || exit 1
  sleep 1
done
busctl --address="$DBUS_SYSTEM_BUS_ADDRESS" call org.freedesktop.Avahi / org.freedesktop.Avahi.Server GetState | grep -qx 'i 2'
echo NATIVE_PRIVATE_AVAHI_BUS_READY
phase=ipp-smb-fixture
ippeveprinter -d "$w/advertised" -p 8631 -r off -k -v AyusOSGenericIPP >"$w/ipp-advertised.log" 2>&1 &
a=$!
ippeveprinter -d "$w/manual" -p 8632 -r off -k -v AyusOSGenericManual >"$w/ipp-manual.log" 2>&1 &
b=$!
for i in $(seq 1 30); do if ss -H -ltn 'sport = :8631' | grep -q :8631 && ss -H -ltn 'sport = :8632' | grep -q :8632; then break; fi; kill -0 "$a" "$b"; sleep 1; done
for ip in 192.0.2.1 '[fd42:aa:2027::1]'; do for port in 8631 8632; do timeout 30 ipptool -tv "ipp://$ip:$port/ipp/print" "$w/health.test" >"$w/health-${port}.log"; done; done
timeout 30 ipptool -tv ipp://192.0.2.1:8631/ipp/print "$w/health.test" > "$w/attrs"
python3 - "$w" <<'PY'
import pathlib,re,sys
w=pathlib.Path(sys.argv[1]);s=(w/'attrs').read_text()
u=re.search(r"printer-uuid +[(][^)]*[)] += urn:uuid:([0-9a-fA-F-]{36})",s)
f=re.search(r"document-format-supported +[(][^)]*[)] += (.+)",s)
m=re.search(r"printer-make-and-model +[(][^)]*[)] += (.+)",s)
assert u and f and m,s
formats=[v.strip() for v in f.group(1).split(',') if v.strip()!='application/octet-stream']
assert formats and all(re.fullmatch(r"[a-zA-Z0-9.+-]+/[a-zA-Z0-9.+-]+",v) for v in formats)
(w/'uuid').write_text(u.group(1)+'\n')
(w/'txt-argv').write_bytes(b'\0'.join(x.encode() for x in ['rp=ipp/print','pdl='+','.join(formats),'UUID='+u.group(1),'ty='+m.group(1).strip(),'txtvers=1','qtotal=1'])+b'\0')
PY
mapfile -d '' -t txt < "$w/txt-argv"
avahi-publish-service --subtype=_print._sub._ipp._tcp AyusOSGenericIPP _ipp._tcp 8631 "${txt[@]}" >"$w/advertiser.log" 2>&1 &
advert=$!
for i in $(seq 1 20); do
  if timeout 20 avahi-browse -rtp _ipp._tcp >"$w/discovery" && grep -Eq '^=.*;IPv4;AyusOSGenericIPP;' "$w/discovery" && grep -Eq '^=.*;IPv6;AyusOSGenericIPP;' "$w/discovery"; then break; fi
  kill -0 "$advert"; sleep 1
done
grep -E '^=.*;IPv4;AyusOSGenericIPP;' "$w/discovery"; grep -E '^=.*;IPv6;AyusOSGenericIPP;' "$w/discovery"
if grep -F AyusOSGenericManual "$w/discovery"; then exit 1; fi
printf 'rc3-share-only\nrc3-share-only\n' | smbpasswd -c "$w/smb.conf" -s -a rc3test
smbd --foreground --no-process-group --configfile "$w/smb.conf" >"$w/smb-server.log" 2>&1 &
smb=$!
for i in $(seq 1 30); do if smbclient "//192.0.2.1/ayusos" -U 'rc3share%rc3-share-only' -c ls >"$w/smb-health"; then break; fi; kill -0 "$smb"; sleep 1; done
grep -F RC3SMB.txt "$w/smb-health"
touch "$w/READY"
wait -n "$a" "$b" "$advert" "$smb"
exit 1

