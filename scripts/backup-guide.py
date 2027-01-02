#!/usr/bin/env python3
"""Read-only setup guide/status launcher; never escalates or alters configuration."""
import html
import json
import re
from pathlib import Path
import subprocess

TITLE = 'Copias de seguridad de AyusOS'
SUPPORTED = {'ext4', 'btrfs', 'xfs'}
PROTECTED = ('/home', '/etc', '/boot', '/nix', '/usr', '/var', '/root', '/tmp', '/opt', '/srv')


def read_json(path, fallback):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return fallback


def zenity(*args, capture=False):
    return subprocess.run(['zenity', '--title=' + TITLE, *args], check=False,
                          capture_output=capture, text=capture)


def clean_label(value):
    if not isinstance(value, str):
        return '—'
    return ''.join(char if char.isprintable() else ' ' for char in value).strip()[:256] or '—'


def mounts(node):
    value = node.get('mountpoints')
    return [point for point in value if isinstance(point, str)] if isinstance(value, list) else []


def protected_mount(point):
    return (point in ('/', '[SWAP]') or
            any(point == root or point.startswith(root + '/') for root in PROTECTED))


def tree_nodes(node, inherited_model=None):
    model = node.get('model') or inherited_model
    yield node, model
    for child in node.get('children', []):
        yield from tree_nodes(child, model)


def candidate_rows(data):
    """List only known non-system block-device filesystems; never auto-select."""
    trees = [list(tree_nodes(root)) for root in data['blockdevices']]
    # Fail closed if lsblk couldn't associate the running system's root mount
    # with a block device. A separate partition on a system disk is not a
    # suitable external backup even when its UUID differs.
    if not any('/' in mounts(node) for tree in trees for node, _ in tree):
        raise ValueError('system disk could not be identified')
    blocked_names = set()
    blocked_uuids = set()
    for tree in trees:
        if any(protected_mount(point) for node, _ in tree for point in mounts(node)):
            blocked_names.update(node['name'] for node, _ in tree)
            blocked_uuids.update(node['uuid'].lower() for node, _ in tree if isinstance(node.get('uuid'), str))
    # The same mapper or filesystem can be represented in multiple lsblk
    # trees; omit ambiguous cloned UUIDs and repeated rows.
    uuid_devices = {}
    for tree in trees:
        for node, _ in tree:
            if isinstance(node.get('uuid'), str):
                uuid_devices.setdefault(node['uuid'].lower(), set()).add(node['name'])
    rows = []
    seen = set()
    for tree in trees:
        if any(node['name'] in blocked_names for node, _ in tree):
            continue
        for node, model in tree:
            name = node['name']
            uuid = node.get('uuid')
            if (name in seen or node.get('fstype') not in SUPPORTED or not isinstance(uuid, str)
                    or not re.fullmatch(r'[a-fA-F0-9][a-fA-F0-9-]{2,127}', uuid)
                    or uuid.lower() in blocked_uuids or len(uuid_devices[uuid.lower()]) != 1):
                continue
            seen.add(name)
            points = mounts(node)
            eligible = [point for point in points if point.startswith('/mnt/')]
            if eligible:
                status = 'Montado bajo /mnt; pendiente de validar'
            elif points:
                status = 'Montaje no admitido; configurar bajo /mnt'
            else:
                status = 'Sin montar; configurar bajo /mnt'
            size = node.get('size')
            capacity = f'{size / (1024 ** 3):.1f} GiB' if isinstance(size, int) and not isinstance(size, bool) and size >= 0 else '—'
            rows.append((clean_label(node.get('path') or name), clean_label(model), capacity,
                         clean_label(node['fstype']), uuid, clean_label(', '.join(points) or 'Sin montar'), status))
    return rows


def show_candidates():
    try:
        result = subprocess.run(['lsblk', '--json', '--bytes', '--output',
                                 'NAME,PATH,MODEL,SIZE,FSTYPE,UUID,MOUNTPOINTS,TYPE'],
                                capture_output=True, text=True, timeout=10, check=True)
        if len(result.stdout) > 1024 * 1024:
            raise ValueError('oversized device list')
        rows = candidate_rows(json.loads(result.stdout))
    except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.SubprocessError):
        zenity('--warning', '--width=620', '--text=No se pudieron identificar de forma inequívoca los discos del sistema. Usa Discos o consulta lsblk con un administrador. No se ha modificado nada.')
        return
    if not rows:
        zenity('--info', '--width=620', '--text=No se encontraron volúmenes candidatos con ext4, Btrfs o XFS y UUID visible. Se excluyen los discos con sistemas de archivos del sistema y los UUID ambiguos. No se ha modificado nada.')
        return
    # These are display-only rows. Even clicking one never runs any action;
    # the result is discarded and explicit declarative configuration is required.
    zenity('--list', '--width=1150', '--height=380', '--ok-label=Cerrar', '--cancel-label=Volver',
           '--text=Volúmenes candidatos detectados. Comprueba que sea un disco independiente. Las filas no activan ni montan ningún destino.',
           '--column=Dispositivo', '--column=Modelo', '--column=Tamaño', '--column=FS',
           '--column=UUID', '--column=Montaje', '--column=Estado', '--',
           *(value for row in rows for value in row), capture=True)


def main():
    config = read_json('/etc/ayusos/backup-public.json', {'enabled': False})
    status = read_json('/var/lib/ayusos/backup-status.json', {})
    if status.get('configurationId') != config.get('configurationId'):
        status = {}
    if config.get('enabled'):
        dest = config.get('repository') or 'Destino remoto configurado'
        message = (
            f"Destino: {dest}\n"
            "Frecuencia: diaria, con comprobación pendiente tras encender el equipo.\n"
            f"Estado: {status.get('message', 'Todavía no hay una copia verificada.')}\n"
            f"Última copia y verificación correctas: {status.get('lastSuccess') or 'Ninguna'}\n\n"
            "Para consultar el estado del servicio y restaurar archivos sin sobrescribir tus documentos, abre la guía."
        )
    else:
        message = (
            "Las copias externas aún no están activadas. No se envían archivos a ningún destino.\n\n"
            "1. Elige un disco externo (preferiblemente independiente) con ext4, Btrfs o XFS.\n"
            "2. Confirma su UUID y configura un montaje del administrador bajo /mnt.\n"
            "3. Crea una contraseña privada y configura el destino en el perfil NixOS siguiendo la guía.\n"
            "4. Solo cuando hayas confirmado y activado el destino comenzarán las copias cifradas.\n\n"
            "Este asistente informa; no formatea, no solicita permisos de administrador ni instala ningún destino."
        )
    while True:
        result = zenity('--question', '--width=660', '--ok-label=Abrir guía', '--cancel-label=Cerrar',
                        '--extra-button=Ver discos', '--text=' + html.escape(message), capture=True)
        if result.stdout.strip() == 'Ver discos':
            show_candidates()
            continue
        if result.returncode != 0:
            return 0
        break
    zenity('--text-info', '--width=820', '--height=640', '--filename=/etc/ayusos/BACKUPS.md',
           '--ok-label=Cerrar')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
