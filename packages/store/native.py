import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path('/etc/nixos')
STATE = 'ayusos-apps.json'
CATALOG = json.loads(Path(__file__).with_name('catalog.json').read_text())


def change(action, key):
    if action not in ('add', 'remove') or key not in CATALOG:
        raise ValueError('Solicitud desconocida.')
    state = ROOT / STATE
    selected = json.loads(state.read_text())
    if not isinstance(selected, list) or not all(k in CATALOG for k in selected):
        raise ValueError('Selección de aplicaciones inválida.')
    if (key in selected) == (action == 'add'):
        raise ValueError('La selección ha cambiado. Vuelve a abrir la tienda.')
    if action == 'add':
        selected.append(key)
    else:
        selected.remove(key)
    with tempfile.TemporaryDirectory(dir=ROOT.parent) as tmp:
        stage = Path(tmp) / 'config'
        shutil.copytree(ROOT, stage, symlinks=True)
        candidate = stage / STATE
        candidate.unlink()
        candidate.write_text(json.dumps(sorted(selected)) + '\n')
        candidate.chmod(0o644)
        subprocess.run(['nixos-rebuild', 'boot', '--flake', f'path:{stage}#ayusos',
                        '--no-write-lock-file'], cwd=tmp, check=True)
        os.replace(candidate, state)


if __name__ == '__main__':
    try:
        with open('/var/lib/ayusos/maintenance.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            change(*sys.argv[1:])
    except BlockingIOError:
        sys.exit('Hay otra operación de mantenimiento en curso.')
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
