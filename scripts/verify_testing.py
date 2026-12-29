"""Verify artifacts from a completed build, without rebuilding or promoting them."""
import hashlib
import json
from pathlib import Path
import sys
from update_system import verify_release


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify(directory, approval, key, commit):
    release = verify_release((approval / 'release.json').read_bytes(), approval / 'release.sig', key)
    if release['commit'] != commit:
        raise ValueError('El commit aprobado difiere del solicitado.')
    for desktop in ('kde', 'xfce'):
        artifact = directory / ('ayusos-RC1-TESTING-' + desktop)
        image, = artifact.glob('*.iso')
        locked = json.loads((artifact / 'flake.lock').read_bytes())['nodes']['nixpkgs']['locked']
        record = release['images'][desktop]
        if (digest(image) != record['sha256'] or locked != release['nixpkgs']
                or digest(artifact / 'managed-packages.json') != release['managed']['sha256']
                or (artifact / 'COMMIT').read_text().strip() != commit):
            raise ValueError('Imagen, revisión o configuración distinta de la aprobada.')
        for result in record['tests'].values():
            proof = result['evidence']
            if not isinstance(proof, str) or len(proof) != 64 or not all(c in '0123456789abcdef' for c in proof):
                raise ValueError('Referencia de evidencia inválida.')
            path = approval / 'evidence' / proof
            if not path.stat().st_size or digest(path) != proof:
                raise ValueError('Evidencia alterada.')


if __name__ == '__main__':
    verify(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
