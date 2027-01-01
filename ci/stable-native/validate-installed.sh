#!/bin/bash
# Machine readbacks on disposable exact first-stable installs. Never on host.
set -Eeuo pipefail
probe_stage=initial
trap 'rc=$?; echo "NATIVE_ASSERTION_ERROR stage=$probe_stage line=$LINENO rc=$rc"; exit "$rc"' ERR
stage(){ probe_stage="$1"; printf 'NATIVE_ASSERTION_BEGIN %s\n' "$probe_stage"; }
ok(){ printf 'NATIVE_ASSERTION_PASS %s\n' "$probe_stage"; }
fail(){ printf 'NATIVE_ASSERTION_FAIL %s\n' "$probe_stage" >&2; exit 1; }
eq(){ local got="$1" want="$2"; printf 'NATIVE_ASSERTION_VALUE %s actual=%q expected=%q\n' "$probe_stage" "$got" "$want"; [[ "$got" == "$want" ]] || fail; ok; }
absent(){ local present=0; if [[ -e "$1" || -L "$1" ]]; then present=1; fi; eq "$present" 0; }
executable(){ local present=0; [[ ! -x "$1" ]] || present=1; eq "$present" 1; }

ed="$1" firmware="$2" mode="$3" lock="$4" cfgsha="$5" pinsha="$6" managedsha="$7" sourcesha="$8" variant="$9"
case "$ed" in kde|xfce);; *) exit 2;; esac
case "$firmware" in bios|uefi);; *) exit 2;; esac
case "$mode" in live|installed);; *) exit 2;; esac
case "$variant" in refuse|plain|encrypted);; *) exit 2;; esac
test "$(id -u)" = 0
case "$(systemd-detect-virt)" in kvm|qemu);; *) exit 1;; esac
serial() { cat "/sys/class/block/$1/serial" 2>/dev/null || cat "/sys/class/block/$1/device/serial"; }
test "$(serial vda):$(serial vdb)" = "ayusos-rc3-$ed-main:ayusos-rc3-$ed-bak"
findmnt -no OPTIONS /mnt/guest | grep -qw ro
if [ "$firmware" = uefi ]; then test -d /sys/firmware/efi; else test ! -d /sys/firmware/efi; fi
grep -Eq '^ID="?ayusos"?$' /etc/os-release
grep -Eq '^AYUSOS_RELEASE="?1.0-STABLE"?$' /etc/os-release
if [ "$mode" = live ]; then
 test -e /etc/ayusos/live
 test ! -e /etc/ayusos/stable-channel.json
 test ! -e /etc/ayusos/testing-channel.json
 if systemctl is-active --quiet ayusos-stable-update.timer; then exit 1; fi
 # Actual live closure (no NVIDIA proprietary/open driver module package present).
 nix-store -qR /run/current-system > /tmp/ayusos-live-native-closure
 if grep -Ei '/[^/]+-(nvidia-x11|nvidia-settings|nvidia-persistenced|nvidia-open|nvidia-kernel)(-|$)' /tmp/ayusos-live-native-closure; then exit 1; fi
 test -z "$(lsmod | awk '$1~/^nvidia/{print $1}')"
 echo "NATIVE_LIVE_${firmware^^}_NO_PROPRIETARY_PASS"
 exit 0
fi
test ! -e /etc/ayusos/live
test "$(findmnt -no FSTYPE /)" = btrfs
findmnt -no UUID / | grep -Fx "$(findmnt -no UUID /home)"
test -s /var/lib/ayusos/factory/manifest.json
btrfs subvolume show /var/lib/ayusos/factory/root | grep -q UUID:
test "$firmware" = uefi
case "$variant" in
encrypted)
 cryptsetup luksDump /dev/vda2 | grep -Eq '^Version:[[:space:]]+2$'
 test -f /boot/grub/grub.cfg
 find /boot/EFI -iname '*.efi' -print | grep -q .
 echo NATIVE_UEFI_LUKS2_BTRFS_GRUB_PASS;;
plain)
 test -f /boot/grub/grub.cfg
 # Plain root on actual disk, not a mapper or virtual encryption layer.
 findmnt -no SOURCE / | grep -Eq '^/dev/vda[0-9]+\['
 test "$(lsblk -nr -o FSTYPE /dev/vda | grep -c crypto_LUKS || true)" = 0
 find /boot/EFI -iname '*.efi' -print | grep -q .
 echo NATIVE_UEFI_PLAIN_BTRFS_GRUB_PASS;;
*) exit 2;;
esac
test "$(sha256sum /etc/nixos/flake.lock | cut -d' ' -f1)" = "$lock"
test "$(stat -c '%u:%a' /etc/nixos/ayusos/config/managed-packages.json)" = "0:644"
test "$(stat -c '%u:%a' /etc/nixos/ayusos/config/kwinrc)" = "0:644"
test "$(stat -c '%u:%a' /etc/nixos/ayusos/config/dolphinrc)" = "0:644"
test "$(stat -c '%u:%a' /etc/nixos/ayusos/config/stable-source-paths.json)" = "0:644"
test "$(stat -c '%u:%a' /etc/nixos/ayusos)" = "0:755"
find /etc/nixos/ayusos -type f -perm /022 -print | grep -q . && exit 1
test -s /etc/nixos/hardware-configuration.nix
echo NATIVE_READONLY_STORE_INSTALL_WRITABLE_SECURE_CONFIG_PASS
stage stable_source_channel_sha
eq "$(sha256sum /etc/nixos/ayusos/config/stable-channel.json | cut -d' ' -f1)" "$cfgsha"
stage installed_original_public_pem_sha
eq "$(sha256sum /etc/ayusos/stable-update-public.pem | cut -d' ' -f1)" f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c
stage legacy_testing_channel_absent
absent /etc/ayusos/testing-channel.json
stage legacy_update_key_absent
absent /etc/ayusos/update-public.pem
stage installed_root_update_executable
executable /run/current-system/sw/bin/ayusos-stable-update
stage installed_graphical_update_executable
executable /run/current-system/sw/bin/ayusos-stable-update-gui
stage stable_timer_active
active=$(systemctl is-active ayusos-stable-update.timer || true)
eq "$active" active
# Actual typed properties. systemctl show is intended for human display and
# formats timespans; D-Bus v262.2 uses b, t, a(sst) respectively.
dest=org.freedesktop.systemd1
unit=/org/freedesktop/systemd1/unit/ayusos_2dstable_2dupdate_2etimer
interface=org.freedesktop.systemd1.Timer
stage stable_timer_persistent
eq "$(busctl --system get-property "$dest" "$unit" "$interface" Persistent)" 'b true'
stage stable_timer_random_delay_us
eq "$(busctl --system get-property "$dest" "$unit" "$interface" RandomizedDelayUSec)" 't 7200000000'
stage closure_python_executable
# Avoid early-close SIGPIPE in a pipefail command substitution. Capture
# complete output and select first executable without breaking upstream pipe.
p=$(nix-store -qR /run/current-system | grep -E '/[^/]+-python3-[0-9]+\.[0-9]+\.[0-9]+$' | while read -r f; do [ ! -x "$f/bin/python3" ] || { echo "$f/bin/python3"; cat >/dev/null; break; }; done)
executable "$p"
stage stable_timer_daily
calendar=$(busctl --system get-property "$dest" "$unit" "$interface" TimersCalendar)
# No scheduler timestamps or machine details required; print only typed
# count/calendar expression and verify exactly once daily at midnight.
"$p" - "$calendar" <<'PYT'
import shlex,sys
x=shlex.split(sys.argv[1])
if len(x)!=5 or x[:4]!=['a(sst)','1','OnCalendar','*-*-* 00:00:00'] or not x[4].isdigit():
    print('NATIVE_ASSERTION_FAIL stable_timer_daily typed_calendar_mismatch')
    raise SystemExit(1)
print('NATIVE_ASSERTION_VALUE stable_timer_daily a(sst) one OnCalendar *-*-* 00:00:00')
PYT
ok
stage offline_default_ipv4_route_count
routes=$(ip route show default)
count=$(printf '%s\n' "$routes" | awk 'NF{n++} END{print n+0}')
eq "$count" 0
stage offline_nonloopback_carrier
for path in /sys/class/net/*; do
 [[ "${path##*/}" = lo ]] && continue
 # Read actual carrier; down interfaces may return EINVAL as documented.
 # Read explicit operstate to distinguish an inaccessible detector from down.
 if read -r carrier < "$path/carrier" 2>/dev/null; then
    printf 'NATIVE_ASSERTION_VALUE offline_nonloopback_carrier carrier=%q\n' "$carrier"
    [[ "$carrier" == 0 ]] || fail
 else
    oper=$(cat "$path/operstate")
    printf 'NATIVE_ASSERTION_VALUE offline_nonloopback_carrier unavailable_operstate=%q\n' "$oper"
    [[ "$oper" == down || "$oper" == lowerlayerdown ]] || fail
 fi
done
ok
stage graphical_desktop_process
case "$ed" in kde) process=plasmashell;; xfce) process=xfce4-panel;; esac
# A login can be authenticated before the compositor/panel starts. Wait
# boundedly for BOTH process and actual graphical logind user session.
running=0; found=0
for attempt in $(seq 1 36); do
 running=0; found=0
 if pgrep -u rc3test "$process" >/dev/null; then running=1; fi
 while read -r sid _; do
   test -n "$sid" || continue
   test "$(loginctl show-session "$sid" -p Name --value)" = rc3test || continue
   type=$(loginctl show-session "$sid" -p Type --value)
   case "$type" in x11|wayland) found=1;; esac
 done < <(loginctl --no-legend list-sessions)
 printf 'NATIVE_GRAPHICAL_READY_WAIT attempt=%s process=%s graphical_session=%s\n' "$attempt" "$running" "$found"
 if [[ "$running" == 1 && "$found" == 1 ]]; then break; fi
 sleep 5
done
eq "$running" 1
stage graphical_login_session
eq "$found" 1
stage booted_profile_identity_equal
same=0; if [[ "$(realpath /run/booted-system)" == "$(realpath /nix/var/nix/profiles/system)" ]]; then same=1; fi
eq "$same" 1
# Compare exact managed catalogue by actual file hashes, not desired Nix text.
stage actual_managed_catalogue_trust
"$p" - "$pinsha" "$managedsha" "$sourcesha" <<'PY2'
import hashlib,json,pathlib,sys
root=pathlib.Path('/etc/nixos/ayusos')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
paths=json.loads((root/'config/stable-source-paths.json').read_bytes())
cat=json.loads(pathlib.Path('/etc/ayusos/stable-managed-source.json').read_bytes())
def check(label,condition,detail=None):
    if detail is not None:print('NATIVE_ASSERTION_VALUE',label,json.dumps(detail,sort_keys=True),flush=True)
    if not condition:raise ValueError('NATIVE_ASSERTION_FAIL '+label)
    print('NATIVE_ASSERTION_PASS',label,flush=True)
check('managed_path_list_sorted_and_unique',paths==sorted(set(paths)),{'count':len(paths)})
actual={name:sha(root/name) for name in paths}
check('managed_catalogue_matches_actual_bytes',cat==actual,{'closureCount':len(cat),'actualCount':len(actual),'mismatchCount':len({k for k in set(cat)|set(actual) if cat.get(k)!=actual.get(k)})})
cfg=json.loads(pathlib.Path('/etc/ayusos/stable-channel.json').read_bytes())
check('installed_channel_matches_installed_source',cfg==json.loads((root/'config/stable-channel.json').read_bytes()))
check('installed_channel_schema_auto_stable',cfg['schemaVersion']==4 and cfg['autoApply'] is True and cfg['channel']=='STABLE' and cfg['minEdgeSequence']>=1,
    {'schemaVersion':cfg['schemaVersion'],'autoApply':cfg['autoApply'],'channel':cfg['channel'],'minEdgeSequence':cfg['minEdgeSequence']})
check('installed_channel_official_url',cfg['url']=='https://raw.githubusercontent.com/julioayusoalende-hue/AyusOS-NixOS/stable-channel')
check('installed_channel_key_matches_public_pem',cfg['keySha256']==sha(pathlib.Path('/etc/ayusos/stable-update-public.pem')))
canon=lambda x:json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
hashraw=lambda x:hashlib.sha256(x).hexdigest()
pin=json.loads(pathlib.Path('/etc/nixos/flake.lock').read_bytes())['nodes']['nixpkgs']['locked']
triple=[hashraw(canon(pin)),sha(root/'config/managed-packages.json'),hashraw(canon(cat))]
for label,actual,expected in zip(('initial_pin_sha','initial_managed_sha','initial_catalogue_sha'),triple,sys.argv[1:]):
    check(label,actual==expected,{'actual':actual,'expected':expected})
print('NATIVE_INITIAL_INDEX_BASE_STATE',json.dumps(dict(zip(('nixpkgsSha256','managedSha256','sourceSha256'),triple)),sort_keys=True))
print('NATIVE_ACTUAL_MANAGED_CATALOGUE_AND_STABLE_TRUST_PASS')
PY2
ok
echo NATIVE_OFFLINE_REAL_DESKTOP_AND_ORIGINAL_CHANNEL_TIMER_PASS
