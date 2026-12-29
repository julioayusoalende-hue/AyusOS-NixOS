#!/usr/bin/env bash
# Read-only Linux/WSL capability report. Does not install or change anything.
set -euo pipefail
python3 - <<'PY'
import json
import os
import platform
import shutil
from pathlib import Path

linux = platform.system() == 'Linux'
release = platform.release().lower()
memory = None
if linux:
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemTotal:'):
            memory = round(int(line.split()[1]) / 1024**2, 1)
free = round(shutil.disk_usage(Path.cwd()).free / 1024**3, 1)
store = Path('/nix/store')
while not store.exists():
    store = store.parent
store_free = round(shutil.disk_usage(store).free / 1024**3, 1)
report = {
    'platform': 'WSL' if 'microsoft' in release else platform.system(),
    'architecture': platform.machine(),
    'logical_cpus': os.cpu_count(),
    'ram_gib': memory,
    'free_gib_in_current_directory': free,
    'nix_store_filesystem_free_gib': store_free,
    'kvm_accessible': os.access('/dev/kvm', os.R_OK | os.W_OK),
    'nix_available': shutil.which('nix') is not None,
    'qemu_available': shutil.which('qemu-system-x86_64') is not None,
    'ovmf_available': any(Path(p).exists() for p in ['/usr/share/OVMF', '/usr/share/edk2']),
}
print(json.dumps(report, indent=2))
PY
