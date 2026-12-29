#!/usr/bin/env bash
# Isolated UEFI guest: only a new qcow2 file is exposed, never a host disk.
set -euo pipefail
name=${1:-kde}
case "$name" in kde|xfce) ;; *) echo "Uso: $0 kde|xfce" >&2; exit 2 ;; esac
project=$(cd "$(dirname "$0")/.." && pwd)
[ -d "$project/result-$name/iso" ] || { echo "Primero construye result-$name." >&2; exit 1; }
iso=$(find -L "$project/result-$name/iso" -maxdepth 1 -name '*.iso' -type f -print -quit)
[ -n "$iso" ] || { echo "Primero construye result-$name." >&2; exit 1; }
[ -r /dev/kvm ] && [ -w /dev/kvm ] || { echo "Se necesita acceso a /dev/kvm." >&2; exit 1; }
command -v qemu-system-x86_64 >/dev/null
command -v qemu-img >/dev/null
firmware=
for directory in /usr/share/edk2 /usr/share/OVMF /usr/share/ovmf; do
  [ ! -d "$directory" ] || firmware=$(find "$directory" -type f -name 'OVMF_CODE*.fd' ! -iname '*secboot*' ! -iname '*ms*' -print -quit)
  [ -z "$firmware" ] || break
done
[ -n "$firmware" ] || { echo "Instala edk2-ovmf para disponer de firmware UEFI." >&2; exit 1; }
variables=${firmware/CODE/VARS}
[ -f "$variables" ] || { echo "No se encontró la plantilla OVMF_VARS correspondiente." >&2; exit 1; }
work="$project/../ayusos-vms/$name"
mkdir -p "$work"
[ -f "$work/OVMF_VARS.fd" ] || cp "$variables" "$work/OVMF_VARS.fd"
[ ! -L "$work/disk.qcow2" ] || { echo "Se rechaza un enlace como disco de pruebas." >&2; exit 1; }
created=false
if [ ! -e "$work/disk.qcow2" ]; then
  created=true
  qemu-img create -f qcow2 "$work/disk.qcow2" 64G
fi
[ -f "$work/disk.qcow2" ] || exit 1
boot="menu=on,order=c"
if [ "$created" = true ] || [ "${2:-}" = recovery ]; then
  boot="$boot,once=d"
fi
exec qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -smp 4 -m 6144 \
  -drive "if=pflash,format=raw,unit=0,readonly=on,file=$firmware" \
  -drive "if=pflash,format=raw,unit=1,file=$work/OVMF_VARS.fd" \
  -drive "file=$work/disk.qcow2,format=qcow2,if=virtio" \
  -cdrom "$iso" -boot "$boot" \
  -nic user,model=virtio-net-pci -device virtio-vga -display gtk
