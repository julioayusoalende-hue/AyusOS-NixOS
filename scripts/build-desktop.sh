#!/usr/bin/env bash
# Run locally on the Linux builder. Never touches a physical disk.
set -euo pipefail
desktop=${1:-kde}
case "$desktop" in kde|xfce) ;; *) echo "Uso: $0 kde|xfce" >&2; exit 2 ;; esac
cd "$(dirname "$0")/.."
command -v nix >/dev/null || { echo "Instala Nix y activa su daemon antes de construir." >&2; exit 1; }
python3 - <<'PY'
import shutil
from pathlib import Path
if shutil.disk_usage('.').free < 40 * 1024**3:
    raise SystemExit('Reserva al menos 40 GiB libres en este volumen; 60 GiB es lo recomendado.')
store = Path('/nix/store')
while not store.exists():
    store = store.parent
available = shutil.disk_usage(store).free / 1024**3
if available < 40:
    raise SystemExit(f'El volumen de /nix tiene {available:.1f} GiB libres. Se requieren 40 GiB para esta compilación; no se ha iniciado.')
PY
nix --extra-experimental-features 'nix-command flakes' flake check --max-jobs 2 --cores 4 --print-build-logs
nix --extra-experimental-features 'nix-command flakes' build \
  ".#iso-$desktop" --out-link "result-$desktop" --max-jobs 2 --cores 4 --print-build-logs
sha256sum "result-$desktop/iso/"*.iso
