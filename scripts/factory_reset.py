"""AyusOS factory checkpoint and OFFLINE Btrfs recovery.

Never run recovery on a mounted installation. Preview is the default operation.
Execution requires the live system and an explicit recovery request.
"""
from pathlib import Path
import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import stat
from contextlib import contextmanager

MODES = {'keep-documents', 'erase-all'}
FACTORY = '@factory'


def run(*args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, text=True, **kwargs)


def output(*args):
    return run(*args, stdout=subprocess.PIPE).stdout.strip()


def system_link(path):
    path = Path(path)
    for _ in range(16):
        value = os.readlink(path)
        if value.startswith('/nix/store/'):
            if not re.fullmatch(r'/nix/store/[a-z0-9]{32}-[^/\n]+', value):
                break
            return value
        if '/' in value or value in {'.', '..'}:
            break
        path = path.parent / value
    raise ValueError('No se pudo identificar la generación de fábrica.')


def capture(root):
    root = Path(root).resolve()
    if root == Path('/') or not root.is_dir():
        raise ValueError('Solo se puede crear el punto de fábrica durante la instalación.')
    factory = root / 'var/lib/ayusos/factory'
    if not os.path.ismount(factory):
        raise ValueError('Falta el subvolumen de fábrica independiente.')
    if (factory / 'manifest.json').exists():
        raise ValueError('El punto de fábrica ya existe; no se sustituye.')
    system = system_link(root / 'nix/var/nix/profiles/system')
    uuid = output('findmnt', '-n', '-o', 'UUID', '-T', root)
    home_uuid = output('findmnt', '-n', '-o', 'UUID', '-T', root / 'home')
    if uuid != home_uuid:
        raise ValueError('La recuperación inicial requiere /home en el mismo Btrfs.')
    os.chmod(factory, 0o700)
    run('btrfs', 'subvolume', 'snapshot', '-r', root, factory / 'root')
    run('btrfs', 'subvolume', 'snapshot', '-r', root / 'home', factory / 'home')
    gcroot = root / 'nix/var/nix/gcroots/ayusos-factory-system'
    gcroot.parent.mkdir(parents=True, exist_ok=True)
    gcroot.symlink_to(system)
    record = {'version': 1, 'filesystem_uuid': uuid, 'system': system,
              'boot_uuid': output('findmnt', '-n', '-o', 'UUID', '-T', root / 'boot')}
    (factory / 'manifest.json').write_text(json.dumps(record, indent=2) + '\n')


def plan(top, mode):
    if mode not in MODES:
        raise ValueError('Selecciona uno de los dos modos de recuperación.')
    top = Path(top).resolve()
    if top == Path('/'):
        raise ValueError('Nunca se restablece el sistema que está en uso.')
    manifest = json.loads((top / FACTORY / 'manifest.json').read_text())
    if manifest.get('version') != 1:
        raise ValueError('Formato de recuperación no reconocido.')
    if not re.fullmatch(r'/nix/store/[a-z0-9]{32}-[^/\n]+', manifest['system']):
        raise ValueError('La generación de fábrica no es válida.')
    if not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', manifest['filesystem_uuid']):
        raise ValueError('UUID de recuperación inválido.')
    for name in ['root', 'home']:
        p = top / FACTORY / name
        if p.is_symlink() or not p.is_dir():
            raise ValueError('Falta una instantánea de fábrica válida.')
    return {'mode': mode, 'system': manifest['system'],
            'preserve': 'Todo /home: documentos, correo, perfiles de aplicaciones y preferencias personales.' if mode == 'keep-documents' else 'No se conserva el contenido actual de /home.',
            'restore': ['sistema', 'aplicaciones de fábrica', 'cuentas y contraseñas iniciales', 'ajustes del sistema'],
            'warning': 'Las cuentas creadas después de instalar desaparecen. No es un borrado seguro del disco ni elimina copias externas.',
            'filesystem_uuid': manifest['filesystem_uuid']}


def purge_subvolume(top, path):
    """Remove a completed transaction, strictly within its renamed old subtree."""
    relative = path.relative_to(top)
    if not str(relative).startswith('@ayusos-before-reset-'):
        raise ValueError('Se rechazó borrar un subvolumen fuera de la transacción.')
    text = output('btrfs', 'subvolume', 'list', '-o', path)
    children = []
    for line in text.splitlines():
        relative_child = line.split(' path ', 1)[1]
        child = (top / relative_child).resolve()
        if not child.is_relative_to(path.resolve()):
            raise ValueError('La lista de subvolúmenes contiene una ruta inesperada.')
        children.append(child)
    for child in sorted(children, key=lambda x: len(x.parts), reverse=True):
        run('btrfs', 'subvolume', 'delete', child)
    run('btrfs', 'subvolume', 'delete', path)


def store_file_exists(store, relative):
    """Resolve Nix links against the offline store, never the live ISO."""
    if store.is_symlink() or store.parent.is_symlink():
        return False
    pending = list(Path(relative).parts)
    current = store
    links = 0
    while pending:
        part = pending.pop(0)
        if part == '..':
            if current == store:
                return False
            current = current.parent
            continue
        if part == '/':
            return False
        candidate = current / part
        if not candidate.is_symlink():
            current = candidate
            continue
        links += 1
        if links > 40:
            return False
        target = candidate.readlink()
        if target.is_absolute():
            if not target.is_relative_to('/nix/store'):
                return False
            target = target.relative_to('/nix/store')
            current = store
        pending[:0] = target.parts
    return current.is_file()


def restore_nested_subvolumes(root):
    """Replace Btrfs snapshot stubs (inode 2) in the new writable root only."""
    for name in ('tmp', 'var/tmp', 'srv', 'var/lib/machines', 'var/lib/portables'):
        path = root / name
        if path.resolve() != path:
            raise ValueError('Ruta inesperada en la instantánea: ' + name)
        if path.is_dir() and path.stat().st_ino == 2:
            path.rmdir()
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            run('btrfs', 'subvolume', 'create', path)
        if path.is_dir() and path.stat().st_ino == 256:
            path.chmod(0o1777 if name in ('tmp', 'var/tmp') else 0o755)


def exchange_subvolumes(active, staged):
    """Linux renameat2: never leave a boot mount point without a name."""
    exchange = ctypes.CDLL(None, use_errno=True).renameat2
    exchange.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                         ctypes.c_char_p, ctypes.c_uint]
    exchange.restype = ctypes.c_int
    at_fdcwd, rename_exchange = -100, 2
    if exchange(at_fdcwd, os.fsencode(active), at_fdcwd, os.fsencode(staged),
                rename_exchange) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(active))


def subvolume_id(path):
    if path.stat().st_ino != 256:
        raise ValueError(f'No es un subvolumen Btrfs: {path.name}')
    return int(output('btrfs', 'inspect-internal', 'rootid', path))


ESP_GUID = 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b'


def partition_pair(devices, root_uuid, esp_uuid):
    """Only direct GPT partitions and one unlocked LUKS2 layer are supported."""
    def unique(field, value):
        rows = [r for r in devices if (r.get(field) or '').lower() == value.lower()]
        if len(rows) != 1:
            raise ValueError('Identidad de disco ausente o duplicada. Desconecta las copias del disco.')
        return rows[0]

    root = unique('uuid', root_uuid)
    esp = unique('uuid', esp_uuid)
    if (root['fstype'] != 'btrfs' or esp['type'] != 'part' or esp['fstype'] != 'vfat'
            or (esp['parttype'] or '').lower() != ESP_GUID or any(esp['mountpoints'] or [])):
        raise ValueError('La ESP debe ser una partición EFI GPT FAT desmontada.')
    source = root
    if root['type'] == 'crypt':
        source = unique('path', root['pkname'])
        if source['fstype'] != 'crypto_LUKS' or source['fsver'] != '2':
            raise ValueError('Se requiere una partición LUKS2.')
    if (source['type'] != 'part' or not source['pkname'] or source['pkname'] != esp['pkname']
            or unique('path', source['pkname'])['type'] != 'disk'):
        raise ValueError('La ESP no pertenece al disco seleccionado.')
    return root['path'], esp['path']


def validate_devices(top, manifest):
    root_uuid, esp_uuid = manifest['filesystem_uuid'], manifest['boot_uuid']
    if not re.fullmatch(r'[0-9a-fA-F]{4}-[0-9a-fA-F]{4}', esp_uuid):
        raise ValueError('UUID EFI inválido.')
    rows = json.loads(output('lsblk', '--json', '--list', '--paths', '--output',
                             'PATH,PKNAME,TYPE,FSTYPE,FSVER,UUID,PARTTYPE,MOUNTPOINTS'))['blockdevices']
    root, esp = partition_pair(rows, root_uuid, esp_uuid)
    mounted = output('findmnt', '-n', '--nofsroot', '-o', 'SOURCE', '-T', top)
    if not os.path.samefile(root, mounted):
        raise ValueError('El volumen montado no corresponde al manifiesto.')
    for path, uuid in [(root, root_uuid), (esp, esp_uuid)]:
        matches = output('blkid', '-c', '/dev/null', '-t', 'UUID=' + uuid, '-o', 'device').splitlines()
        if (len(matches) != 1 or not os.path.samefile(path, matches[0])
                or not os.path.samefile(path, '/dev/disk/by-uuid/' + uuid)):
            raise ValueError('El UUID de recuperación no es inequívoco.')
    return root, esp


def inspect_recovery(top, mode):
    plan(top, mode)
    manifest = json.loads((top / FACTORY / 'manifest.json').read_text())
    devices = validate_devices(top, manifest)
    pending = pending_mode(top)
    if pending and pending != mode:
        raise ValueError('El modo no coincide con la operación pendiente.')
    return manifest, devices, pending


def restore_offline(top, mode, resume_only=False, marker=None):
    top = Path(top).resolve()
    review = plan(top, mode)
    # The filesystem may be mounted exactly once, at our own top-level mount.
    mounted = json.loads(output('findmnt', '-J', '-o', 'UUID,TARGET'))
    def walk(items):
        for item in items:
            yield item
            yield from walk(item.get('children', []))
    matches = [m for m in walk(mounted['filesystems']) if m.get('uuid') == review['filesystem_uuid']]
    if len(matches) != 1 or Path(matches[0]['target']).resolve() != top:
        raise ValueError('Desmonta la instalación antes de restablecerla.')
    factory = top / FACTORY
    manifest = json.loads((factory / 'manifest.json').read_text())
    validate_devices(top, manifest)
    baseline = Path(manifest['system']).name
    for executable in ['bin/switch-to-configuration', 'sw/bin/nix-env']:
        if not store_file_exists(top / '@nix/store', Path(baseline) / executable):
            raise ValueError('El cierre de fábrica está incompleto. No se ha modificado la instalación.')
    if not re.fullmatch(r'[0-9a-fA-F]{4}-[0-9a-fA-F]{4}', manifest['boot_uuid']):
        raise ValueError('La partición EFI de fábrica no es válida.')
    for subvolume in ['@', '@home', '@nix', '@log', '@cache']:
        if (top / subvolume).is_symlink() or not (top / subvolume).is_dir():
            raise ValueError('La disposición de subvolúmenes no es compatible.')
    mapping = {'root': '@', 'log': '@log', 'cache': '@cache'}
    if mode == 'erase-all':
        mapping['home'] = '@home'
    journal = factory / 'transaction.json'
    temporary = journal.with_suffix('.tmp')
    identity = {'version': 2, 'mode': mode, 'filesystem_uuid': review['filesystem_uuid'],
                'boot_uuid': manifest['boot_uuid'], 'system': manifest['system']}
    state = dict(identity, stage='preparing', old={}, new={})
    phases = ['preparing', *('exchanging-' + k for k in mapping),
              'installing-bootloader', 'purging-old-state']

    def sync_directory(directory):
        fd = os.open(directory, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def record(stage):
        state['stage'] = stage
        with temporary.open('x') as stream:
            json.dump(state, stream)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(journal)
        sync_directory(factory)

    def volume_id(path):
        if path.is_symlink() or not path.is_dir():
            raise ValueError(f'Subvolumen inesperado: {path.name}')
        return subvolume_id(path)

    def require(condition):
        if not condition:
            raise ValueError('Transacción incompatible. Se conserva el estado para revisión manual.')

    if factory.is_symlink() or journal.is_symlink() or temporary.is_symlink():
        raise ValueError('Registro de recuperación no válido.')
    if temporary.exists():
        require(temporary.is_file())
        temporary.unlink()  # No operation starts until the journal rename is durable.
    if journal.exists():
        state = json.loads(journal.read_text())
        require(isinstance(state, dict) and all(state.get(k) == v for k, v in identity.items()))
        require(state.get('stage') in phases and isinstance(state.get('old'), dict)
                and isinstance(state.get('new'), dict) and state['old'].keys() == mapping.keys()
                and state['new'].keys() <= mapping.keys())
        print('Reanudando desde', state['stage'], flush=True)
    else:
        if resume_only:
            raise ValueError('No hay una recuperación pendiente en esta partición.')
        require(not any(top.glob('@ayusos-*reset-*')))
        state['old'] = {name: volume_id(top / path) for name, path in mapping.items()}
        record('preparing')

    if marker is not None:
        marker.touch()
    if state['stage'] == 'preparing':
        for name, active in mapping.items():
            require(volume_id(top / active) == state['old'][name])
            staged = top / ('@ayusos-reset-' + name)
            require(not staged.is_symlink() and not (top / ('@ayusos-before-reset-' + name)).exists())
            if name in state['new']:
                require(volume_id(staged) == state['new'][name])
                continue
            if not staged.exists():
                if name in ('root', 'home'):
                    run('btrfs', 'subvolume', 'snapshot', factory / name, staged)
                else:
                    run('btrfs', 'subvolume', 'create', staged)
            staged_id = volume_id(staged)
            if name == 'root':
                restore_nested_subvolumes(staged)
            state['new'][name] = staged_id
            record('preparing')
        record('exchanging-root')

    require(state['new'].keys() == mapping.keys())
    for name, active in mapping.items():
        current = top / active
        staged = top / ('@ayusos-reset-' + name)
        previous = top / ('@ayusos-before-reset-' + name)
        old, new = state['old'][name], state['new'][name]
        require(old != new and not staged.is_symlink() and not previous.is_symlink())
        if state['stage'] == 'exchanging-' + name:
            if volume_id(current) == old:
                require(volume_id(staged) == new and not previous.exists())
                exchange_subvolumes(current, staged)
            require(volume_id(current) == new)
            if staged.exists():
                require(volume_id(staged) == old and not previous.exists())
                staged.rename(previous)
            require(volume_id(previous) == old)
            sync_directory(top)
            record(phases[phases.index(state['stage']) + 1])
        require(volume_id(current) == new and not staged.exists())
        if previous.exists():
            require(volume_id(previous) == old)
        else:
            require(state['stage'] == 'purging-old-state')

    if state['stage'] == 'installing-bootloader':
        install_bootloader(top, manifest)
        record('purging-old-state')
    for name in mapping:
        previous = top / ('@ayusos-before-reset-' + name)
        if previous.exists():
            purge_subvolume(top, previous)
    sync_directory(top)
    journal.unlink()
    sync_directory(factory)


def install_bootloader(top, manifest):
    root = Path(tempfile.mkdtemp(prefix='ayusos-restored-', dir=top.parent))
    mounts = []
    try:
        device, esp = validate_devices(top, manifest)
        for mountpoint, subvol in [(root, '@'), (root / 'home', '@home'), (root / 'nix', '@nix'),
                                  (root / 'var/log', '@log'), (root / 'var/cache', '@cache')]:
            mountpoint.mkdir(parents=True, exist_ok=True)
            run('mount', '-t', 'btrfs', '-o', 'subvol=' + subvol, device, mountpoint)
            mounts.append(mountpoint)
        if validate_devices(top, manifest) != (device, esp):
            raise ValueError('Cambió el disco durante la recuperación.')
        run('mount', '-t', 'vfat', esp, root / 'boot')
        mounts.append(root / 'boot')
        baseline = manifest['system']
        run('nixos-enter', '--root', root, '--', baseline + '/sw/bin/nix-env',
            '--profile', '/nix/var/nix/profiles/system', '--set', baseline)
        run('nixos-enter', '--root', root, '--', baseline + '/bin/switch-to-configuration', 'boot')
    finally:
        for mountpoint in reversed(mounts):
            run('umount', mountpoint)
        root.rmdir()


@contextmanager
def device_mount(device, writable=False):
    if not stat.S_ISBLK(os.stat(device).st_mode):
        raise ValueError('Selecciona una partición Btrfs, no un archivo.')
    uuid = output('blkid', '-s', 'UUID', '-o', 'value', device)
    mounted = output('findmnt', '-rn', '-o', 'UUID').splitlines()
    if not uuid or uuid in mounted:
        raise ValueError('La partición está montada. Desmóntala antes de continuar.')
    with tempfile.TemporaryDirectory(prefix='ayusos-recovery-', dir='/run') as work:
        run('mount', '-t', 'btrfs', '-o', 'subvolid=5,' + ('rw' if writable else 'ro,rescue=nologreplay'), device, work)
        try:
            yield Path(work)
        finally:
            run('umount', work)


def pending_mode(top):
    journal = top / FACTORY / 'transaction.json'
    if journal.is_symlink() or (top / FACTORY).is_symlink():
        raise ValueError('Registro no válido.')
    if not journal.exists():
        return None
    data = json.loads(journal.read_text())
    if not isinstance(data, dict) or data.get('version') != 2 or data.get('mode') not in MODES:
        raise ValueError('Se requiere revisar el registro anterior manualmente.')
    return data['mode']


def start_worker(device, mode, resume_only):
    # Stable device identity across restarts. A private mount namespace dies
    # with the worker even if SIGKILL prevents the Python finally blocks.
    uuid = output('blkid', '-s', 'UUID', '-o', 'value', device)
    if not re.fullmatch(r'[0-9a-fA-F-]{36}', uuid):
        raise ValueError('UUID de dispositivo no válido.')
    stable = '/dev/disk/by-uuid/' + uuid
    if not os.path.samefile(device, stable):
        raise ValueError('El identificador del disco no es inequívoco.')
    run('systemd-run', '--wait', '--collect', '--unit=ayusos-restore',
        '--property=PrivateMounts=yes', '--property=Restart=on-abnormal',
        '--property=RestartSec=2s', '--property=StartLimitBurst=3',
        '--property=StartLimitIntervalSec=10min',
        '--property=RuntimeDirectory=ayusos-restore',
        '--property=RuntimeDirectoryPreserve=restart',
        '/run/current-system/sw/bin/ayusos-factory-backend',
        'worker-resume' if resume_only else 'worker',
        '--root', stable, '--mode', mode, '--confirm', 'RESTABLECER')


def boot_target():
    # Never infer permission to restore from files found on an arbitrary disk.
    args = [v.split('=', 1)[1] for v in Path('/proc/cmdline').read_text().split()
            if v.startswith('ayusos.resume=')]
    if len(args) != 1 or not re.fullmatch(r'[0-9a-fA-F-]{36}', args[0]):
        raise ValueError('Indica un único UUID de recuperación.')
    return '/dev/disk/by-uuid/' + args[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['capture', 'plan', 'restore', 'device-plan', 'device-status', 'device-restore', 'worker', 'worker-resume', 'boot-resume'])
    parser.add_argument('--root')
    parser.add_argument('--mode', choices=sorted(MODES), default='keep-documents')
    parser.add_argument('--confirm')
    args = parser.parse_args()
    if args.action == 'boot-resume':
        args.root = boot_target()
        run('udevadm', 'wait', '--timeout=30', args.root)
    elif not args.root:
        parser.error('Falta --root')
    if args.action == 'capture':
        capture(args.root)
    elif args.action == 'plan':
        print(json.dumps(plan(args.root, args.mode), ensure_ascii=False, indent=2))
    elif args.action == 'device-status':
        with device_mount(args.root) as top:
            inspect_recovery(top, pending_mode(top) or args.mode)
            print(pending_mode(top) or 'new')
    elif args.action == 'device-plan':
        with device_mount(args.root) as top:
            inspect_recovery(top, args.mode)
            print(json.dumps(plan(top, args.mode), ensure_ascii=False, indent=2))
    else:
        if args.confirm != 'RESTABLECER' or os.geteuid() != 0:
            raise ValueError('Se requiere confirmación explícita y autenticación administrativa.')
        if not Path('/etc/ayusos/live').exists():
            raise ValueError('Inicia el USB de AyusOS para restablecer el sistema fuera de línea.')
        cmdline = Path('/proc/cmdline').read_text().split()
        if (not Path('/etc/ayusos/experimental-factory-reset').exists()
                and 'ayusos.recovery=1' not in cmdline
                and not (args.action in ('boot-resume', 'worker-resume')
                         and any(v.startswith('ayusos.resume=') for v in cmdline)
                         and os.path.samefile(args.root, boot_target()))):
            raise ValueError('Inicia el USB con ayusos.recovery=1 para habilitar la recuperación.')
        if args.action in ('device-restore', 'boot-resume'):
            with device_mount(args.root) as top:
                pending = pending_mode(top)
                if args.action == 'boot-resume':
                    if not pending:
                        return
                    args.mode = pending
                if pending and pending != args.mode:
                    raise ValueError('El modo no coincide con la operación pendiente.')
                inspect_recovery(top, args.mode)
            start_worker(args.root, args.mode, bool(pending))
        elif args.action in ('worker', 'worker-resume'):
            marker = Path('/run/ayusos-restore/started')
            with device_mount(args.root) as top:
                before = inspect_recovery(top, args.mode)
            with device_mount(args.root, writable=True) as top:
                # Replay may have exposed a different transaction or device.
                if inspect_recovery(top, args.mode) != before:
                    raise ValueError('Cambió el estado tras reproducir el registro. Revisa la operación de nuevo.')
                journal = top / FACTORY / 'transaction.json'
                if marker.exists() and not journal.exists():
                    return  # A previous worker finished before reporting success.
                restore_offline(top, args.mode, args.action == 'worker-resume', marker)
        else:
            restore_offline(args.root, args.mode)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
