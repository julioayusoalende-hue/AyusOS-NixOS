"""Checks before Calamares performs any partition job."""
from pathlib import Path
import json
import libcalamares


def pretty_name():
    return 'Comprobando los requisitos de instalación de AyusOS'


def run():
    if not Path('/sys/firmware/efi').is_dir():
        return ('Arranca el USB en modo UEFI',
                'Esta primera edición requiere UEFI. Reinicia y elige la entrada UEFI del USB.')
    desktop = libcalamares.globalstorage.value('packagechooser_packagechooser')
    if desktop not in ('plasma6', 'xfce'):
        return ('Selecciona un escritorio', 'Las opciones admitidas son KDE Plasma y Xfce.')
    partitions = libcalamares.globalstorage.value('ayusosPartitionPlan')
    if not partitions:
        return ('No se pudo verificar el particionado', 'Falta el plan de particiones de Calamares.')
    roots = [p for p in partitions if p.get('mountPoint') == '/']
    if not roots or str(roots[0].get('fs')).lower() != 'btrfs':
        return ('Selecciona Btrfs para la raíz',
                'El restablecimiento de fábrica de esta edición requiere Btrfs.')
    homes = [p for p in partitions if p.get('mountPoint') == '/home']
    if homes:
        return ('Usa el esquema de subvolúmenes de AyusOS',
                'La primera edición crea /home en el mismo Btrfs. No selecciones una partición /home separada.')
    payload = Path('@AYUSOS_PAYLOAD@')
    try:
        lock = json.loads((payload / 'flake.lock').read_text())
        assert 'nixpkgs' in lock['nodes']
        assert (payload / 'modules/maintenance.nix').is_file()
    except (OSError, ValueError, AssertionError, KeyError):
        return ('El medio de instalación está incompleto',
                'Vuelve a descargar la imagen y comprueba su suma SHA-256.')
    libcalamares.globalstorage.insert("nixos_allow_unfree", True)
    return None
