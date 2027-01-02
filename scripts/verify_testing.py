"""Verify artifacts from a completed build, without rebuilding or promoting them."""
import hashlib
import json
from pathlib import Path
import sys
from update_system import CHANNELS, LEGACY_CHANNEL, verify_release


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify(directory, approval, key, commit, channel='RC1-TESTING'):
    if channel not in CHANNELS:
        raise ValueError('Canal de validación desconocido.')
    release = verify_release((approval / 'release.json').read_bytes(), approval / 'release.sig', key,
                             expected_channel=channel)
    if release['commit'] != commit:
        raise ValueError('El commit aprobado difiere del solicitado.')
    for desktop in ('kde', 'xfce'):
        artifact = directory / ('ayusos-' + channel + '-' + desktop)
        image, = artifact.glob('*.iso')
        if channel != LEGACY_CHANNEL and image.name != 'AyusOS-NixOS-' + channel + '-' + desktop + '.iso':
            raise ValueError('Nombre de imagen incompatible con el canal.')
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
    verify(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4],
           sys.argv[5] if len(sys.argv) > 5 else 'RC1-TESTING')
