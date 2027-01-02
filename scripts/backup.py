#!/usr/bin/env python3
"""Fail-closed, explicitly configured external Restic backups for AyusOS.

No mount discovery is used to silently choose media. Local operations pin the
validated repository directory and secret file with inherited descriptors, so a
late unmount cannot redirect Restic to a same-named directory on the system disk.
"""
import argparse
import contextlib
import datetime as dt
import fcntl
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import stat
import subprocess
import sys
import tempfile
import time
import warnings
from urllib.parse import urlsplit

SOURCES = ('/home', '/etc/nixos')
EXCLUDES = ('/home/*/.cache', '/home/*/.local/share/Trash')
STATE = Path('/var/lib/ayusos')
SECRET_DIR = STATE / 'secrets'
PASSWORD = SECRET_DIR / 'restic-password'
TAG_FILE = SECRET_DIR / 'restic-managed-tag'
REMOTE_BACKENDS = {'sftp', 's3', 'rest', 'azure', 'b2', 'gs', 'swift', 'rclone'}
PROVIDER_ENV_PREFIXES = ('RESTIC_', 'AWS_', 'AZURE_', 'B2_', 'GOOGLE_', 'GS_', 'OS_', 'ST_', 'SWIFT_', 'RCLONE_')
LOCAL_FS = {'ext4', 'btrfs', 'xfs'}
ENV_NAMES = {'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN',
             'AWS_DEFAULT_REGION', 'AWS_REGION', 'B2_ACCOUNT_ID', 'B2_ACCOUNT_KEY',
             'AZURE_ACCOUNT_NAME', 'AZURE_ACCOUNT_KEY', 'AZURE_ACCOUNT_SAS',
             'GOOGLE_PROJECT_ID', 'GOOGLE_APPLICATION_CREDENTIALS',
             'OS_USERNAME', 'OS_PASSWORD', 'OS_AUTH_URL', 'OS_PROJECT_NAME',
             'OS_USER_DOMAIN_NAME', 'OS_PROJECT_DOMAIN_NAME', 'OS_REGION_NAME',
             'OS_APPLICATION_CREDENTIAL_ID', 'OS_APPLICATION_CREDENTIAL_SECRET',
             'OS_AUTH_TOKEN', 'RESTIC_REST_USERNAME', 'RESTIC_REST_PASSWORD',
             'RCLONE_CONFIG'}
DIRECTORIES = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
REGULAR = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
UUID_PATTERN = re.compile(r'^[a-fA-F0-9][a-fA-F0-9-]{2,127}$')


class BackupError(Exception):
    pass


def absolute(path):
    if not isinstance(path, str) or not path.startswith('/') or '\0' in path or '\n' in path or os.path.normpath(path) != path:
        raise BackupError('La ruta debe ser absoluta, literal y normalizada.')
    return Path(path)


def under(path, parent):
    return path == parent or parent in path.parents


def check_directory(fd, uid=0):
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid or info.st_mode & 0o022:
        raise BackupError('La carpeta debe pertenecer al administrador y no permitir escritura a terceros.')


def open_trusted_directory(path, uid=0):
    """Walk every directory without following symlinks or writable ancestors."""
    path = absolute(str(path))
    fd = os.open('/', DIRECTORIES)
    try:
        check_directory(fd, uid)
        for part in path.parts[1:]:
            child = os.open(part, DIRECTORIES, dir_fd=fd)
            os.close(fd)
            fd = child
            check_directory(fd, uid)
        return fd
    except BaseException:
        os.close(fd)
        raise


def secure_secret_info(info, uid=0):
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != uid or info.st_mode & 0o077
            or info.st_nlink != 1 or info.st_size < 1 or info.st_size > 64 * 1024):
        raise BackupError('La credencial debe ser un archivo privado del administrador (0600 o 0400).')


def open_secret(path):
    path = absolute(str(path))
    if any(under(path, Path(x)) for x in ('/nix/store', '/home', '/etc/nixos')):
        raise BackupError('Las credenciales deben quedar fuera del almacén Nix y de las carpetas respaldadas.')
    parent = open_trusted_directory(path.parent)
    try:
        fd = os.open(path.name, REGULAR, dir_fd=parent)
        try:
            secure_secret_info(os.fstat(fd))
            return fd
        except BaseException:
            os.close(fd)
            raise
    finally:
        os.close(parent)


def read_secret(fd):
    with os.fdopen(os.dup(fd), 'rb') as stream:
        return stream.read(64 * 1024 + 1)


def mount_info(path, exact=True):
    result = subprocess.run(['findmnt', '--json', '--mountpoint' if exact else '--target', str(path),
                             '--output', 'TARGET,SOURCE,FSTYPE,UUID,ID,FSROOT,OPTIONS'],
                            capture_output=True, text=True, timeout=15, check=False)
    if result.returncode:
        raise BackupError('El destino no está montado. No se ha iniciado ninguna copia.')
    try:
        entries = json.loads(result.stdout)['filesystems']
        if len(entries) != 1:
            raise ValueError('ambiguous mount')
        return entries[0]
    except (ValueError, KeyError, TypeError) as error:
        raise BackupError('No se pudo identificar de forma inequívoca el volumen.') from error


def mount_id(fd):
    text = Path(f'/proc/self/fdinfo/{fd}').read_text()
    match = re.search(r'^mnt_id:\s+(\d+)$', text, re.M)
    if match is None:
        raise BackupError('No se pudo fijar la identidad del montaje.')
    return int(match.group(1))


def validate_local_config(repository, mount_point, uuid):
    repo, mount = absolute(repository), absolute(mount_point)
    # Dedicated, administrator-managed mount below /mnt. Desktop automounts
    # under /run/media, /media or /home can be controlled by unprivileged users.
    if not under(mount, Path('/mnt')) or mount == Path('/mnt') or repo.parent != mount:
        raise BackupError('El repositorio debe ser una carpeta directa de un montaje dedicado bajo /mnt.')
    if not isinstance(uuid, str) or not UUID_PATTERN.fullmatch(uuid):
        raise BackupError('Debe configurarse el UUID del sistema de archivos externo.')
    if repo.name in ('', '.', '..'):
        raise BackupError('Nombre de carpeta de destino no válido.')
    return repo, mount


def validate_mount_entry(entry, mount_point, uuid, source_entries):
    if entry.get('target') != str(mount_point) or str(entry.get('uuid') or '').lower() != uuid.lower():
        raise BackupError('El volumen montado no corresponde al UUID confirmado.')
    # Refuse bind mounts of arbitrary subdirectories and non-POSIX permissions.
    if entry.get('fstype') not in LOCAL_FS or entry.get('fsroot') != '/' or 'rw' not in str(entry.get('options', '')).split(','):
        raise BackupError('El destino debe ser un sistema ext4, Btrfs o XFS montado por su raíz y en escritura.')
    if not isinstance(entry.get('id'), (int, str)) or not str(entry['id']).isdigit():
        raise BackupError('No se pudo confirmar la identidad del montaje.')
    for item in source_entries:
        if item.get('uuid') and item['uuid'].lower() == uuid.lower():
            raise BackupError('El destino pertenece al mismo sistema de archivos que los datos originales.')
        if str(item.get('id')) == str(entry['id']):
            raise BackupError('El destino es el mismo montaje que los datos originales.')
    return int(entry['id'])


def check_repo_tree(repo_fd, expected_mount_id=None, uid=0):
    """Reject link/device/mount surprises before running Restic as root."""
    check_directory(repo_fd, uid)
    expected = os.fstat(repo_fd)
    permitted = {'config', 'data', 'index', 'keys', 'locks', 'snapshots'}
    # Open a fresh directory description relative to the pinned fd, not its
    # pathname and not a dup. Reusing the directory stream can yield stale
    # EOF/cookies on Btrfs after an earlier scan or a repository update.
    scan_fd = os.open('.', DIRECTORIES, dir_fd=repo_fd)
    top = None

    def scan_error(error):
        raise BackupError('No se pudo revisar todo el repositorio; no se modificará.') from error

    def verify_root(fd):
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino) != (expected.st_dev, expected.st_ino):
            raise BackupError('Cambió la identidad de la carpeta; no se modificará.')
        if expected_mount_id is not None and mount_id(fd) != expected_mount_id:
            raise BackupError('Cambió la identidad del montaje; no se modificará.')

    try:
        verify_root(scan_fd)
        # One traversal, with the top-level entries from the first yield.
        # Errors must not silently skip an unreadable subtree.
        for current, dirs, files, fd in os.fwalk('.', dir_fd=scan_fd,
                                                  follow_symlinks=False, onerror=scan_error):
            check_directory(fd, uid)
            if expected_mount_id is not None and mount_id(fd) != expected_mount_id:
                raise BackupError('Hay otro montaje dentro del repositorio; no se modificará.')
            if top is None:
                if current != '.':
                    raise BackupError('No se pudo revisar la raíz del repositorio; no se modificará.')
                verify_root(fd)
                top = set(dirs + files)
                if top and ('config' not in top or not top.issubset(permitted)):
                    raise BackupError('La carpeta no está vacía ni es un repositorio Restic reconocible; no se modificará.')
            for name in dirs + files:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if (info.st_uid != uid or info.st_mode & 0o022 or info.st_dev != expected.st_dev
                        or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode))
                        or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1)):
                    raise BackupError('El repositorio contiene enlaces, archivos especiales o permisos inseguros.')
                if stat.S_ISDIR(info.st_mode):
                    child = os.open(name, DIRECTORIES, dir_fd=fd)
                    try:
                        if expected_mount_id is not None and mount_id(child) != expected_mount_id:
                            raise BackupError('Hay otro montaje dentro del repositorio; no se modificará.')
                    finally:
                        os.close(child)
        if top is None:
            raise BackupError('No se pudo revisar la raíz del repositorio; no se modificará.')
        return not top
    finally:
        os.close(scan_fd)


@contextlib.contextmanager
def local_repository(config):
    repo, mount = validate_local_config(config['repository'], config['mountPoint'], config['filesystemUUID'])
    entry = mount_info(mount)
    source_entries = [mount_info(path, exact=False) for path in ('/', *SOURCES)]
    expected_mount_id = validate_mount_entry(entry, mount, config['filesystemUUID'], source_entries)
    mount_fd = open_trusted_directory(mount)
    try:
        # Compare the real fd's kernel mount ID, not merely the apparent path.
        if mount_id(mount_fd) != expected_mount_id:
            raise BackupError('El montaje cambió durante la comprobación; no se ha iniciado ninguna copia.')
        if os.fstat(mount_fd).st_dev in {os.stat(path).st_dev for path in ('/', *SOURCES)}:
            raise BackupError('El destino no es un sistema de archivos distinto.')
        try:
            repo_fd = os.open(repo.name, DIRECTORIES, dir_fd=mount_fd)
        except FileNotFoundError:
            if not config['initialize']:
                raise BackupError('El repositorio no existe; habilita expresamente su inicialización tras revisar el destino.')
            os.mkdir(repo.name, 0o700, dir_fd=mount_fd)
            repo_fd = os.open(repo.name, DIRECTORIES, dir_fd=mount_fd)
        try:
            if mount_id(repo_fd) != expected_mount_id:
                raise BackupError('El repositorio está en un montaje distinto del confirmado.')
            empty = check_repo_tree(repo_fd, expected_mount_id)
            if empty and not config['initialize']:
                raise BackupError('La carpeta está vacía. La creación del repositorio requiere autorización expresa.')
            # Keep the fd alive across every Restic process and pass explicitly.
            yield f'local:/proc/self/fd/{repo_fd}', repo_fd, empty
        finally:
            os.close(repo_fd)
    finally:
        os.close(mount_fd)


def remote_uri(repo):
    if not isinstance(repo, str) or any(c in repo for c in ('\n', '\r', '\0', '?', '#')):
        raise BackupError('Destino remoto no válido.')
    backend, sep, value = repo.partition(':')
    if not sep or backend not in REMOTE_BACKENDS or not value:
        raise BackupError('El destino remoto no pertenece a un tipo Restic admitido.')
    if 'http://' in repo.lower() or (backend == 'rest' and not value.startswith('https://')):
        raise BackupError('El destino debe usar HTTPS o SSH; no se admite HTTP sin cifrar.')
    # Repository locations are public Nix configuration, never secret store.
    # Reject all userinfo except a plain SSH username in the conventional
    # sftp:user@host:/path shorthand. Query/fragment and URL userinfo could
    # otherwise leak access tokens, even where no password is specified.
    if '@' in repo and not re.fullmatch(r'sftp:[a-zA-Z0-9._-]+@[a-zA-Z0-9._-]+:/[^@]*', repo):
        raise BackupError('No pongas credenciales en la URI del repositorio; usa el archivo privado.')
    return repo


def secure_auth_url(value):
    try:
        parsed = urlsplit(value)
        if (parsed.scheme.lower() != 'https' or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.query or parsed.fragment):
            raise ValueError('insecure auth URL')
    except ValueError as error:
        raise BackupError('La URL de autenticación remota debe ser HTTPS y no contener credenciales.') from error


def check_auxiliary_transport(raw):
    # These private files contain provider-specific settings. Refuse explicit
    # plaintext endpoints and common opt-outs from TLS validation; remote
    # provider behavior still requires separate deployment-specific testing.
    text = raw.decode('utf-8').lower().replace('\\/', '/')
    if ('http://' in text or re.search(
            r'(?m)^\s*(?:no_check_certificate|disable_ssl|insecure_skip_verify|tls_skip_verify|skip_tls_verify)\s*=\s*(?:true|yes|1|on)\s*$', text)):
        raise BackupError('El archivo de acceso contiene una opción de transporte insegura.')


def parse_environment(raw):
    result = {}
    for line in raw.decode('utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        key, sep, value = line.partition('=')
        if not sep or key not in ENV_NAMES or key in result:
            raise BackupError('Credencial remota no admitida o duplicada; usa solo variables de acceso documentadas.')
        try:
            tokens = shlex.split(value, comments=False, posix=True)
        except ValueError as error:
            raise BackupError('Formato de credenciales remoto no válido.') from error
        if len(tokens) != 1 or not tokens[0] or '\0' in tokens[0]:
            raise BackupError('Formato de credenciales remoto no válido.')
        # Credential paths must themselves obey the private-file rule. Do not
        # allow arbitrary executable commands or Restic arguments from env files.
        if key == 'OS_AUTH_URL':
            secure_auth_url(tokens[0])
        if key in ('GOOGLE_APPLICATION_CREDENTIALS', 'RCLONE_CONFIG'):
            with contextlib.closing(os.fdopen(open_secret(tokens[0]), 'rb')) as stream:
                check_auxiliary_transport(stream.read(64 * 1024 + 1))
        result[key] = tokens[0]
    return result


def write_private_once(parent, name, data):
    """Publish a complete private file atomically, never replacing an existing one."""
    temporary = '.ayusos-secret-' + secrets.token_hex(16)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
        os.fsync(parent)
    finally:
        os.unlink(temporary, dir_fd=parent)
        os.fsync(parent)


def managed_tag():
    parent = open_trusted_directory(SECRET_DIR)
    try:
        try:
            write_private_once(parent, TAG_FILE.name,
                               ('ayusos-managed-' + secrets.token_hex(16) + '\n').encode('ascii'))
        except FileExistsError:
            pass
    finally:
        os.close(parent)
    fd = open_secret(TAG_FILE)
    try:
        tag = read_secret(fd).decode('ascii').strip()
    finally:
        os.close(fd)
    if not re.fullmatch(r'ayusos-managed-[0-9a-f]{32}', tag):
        raise BackupError('Identificador de retención no válido; se ha bloqueado la tarea.')
    return tag


def run_restic(repository, password_fd, repo_fd, args, environment=None, capture=False, binary='restic'):
    fds = (password_fd,) if repo_fd is None else (password_fd, repo_fd)
    cmd = [binary, '--repo', repository, '--password-file', f'/proc/self/fd/{password_fd}',
           '--no-cache', *args]
    # Do not let service diagnostics expose paths, credentials or provider
    # responses to the status UI. Exceptions report only the stage and exit code.
    env = {key: value for key, value in os.environ.items()
           if key not in ENV_NAMES and not key.startswith(PROVIDER_ENV_PREFIXES)}
    env.update(environment or {})
    return subprocess.run(cmd, pass_fds=fds, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, env=env, check=False)


def checked(result, stage):
    if result.returncode:
        raise BackupError(f'Restic no completó la fase {stage} (código {result.returncode}).')
    return result


def backup_to(repository, password_fd, repo_fd, empty, config, tag, environment=None,
              sources=SOURCES, binary='restic', after_backup=None):
    def run(args):
        return run_restic(repository, password_fd, repo_fd, args, environment, binary=binary)
    if empty:
        checked(run(['init']), 'crear repositorio cifrado')
    else:
        result = run(['--no-lock', 'cat', 'config'])
        if result.returncode == 10 and repo_fd is None and config['initialize']:
            checked(run(['init']), 'crear repositorio cifrado')
        else:
            checked(result, 'verificar repositorio y contraseña')
    # Refuse pruning or reporting success after any partial/read error (Restic 3).
    checked(run(['backup', '--tag', tag, '--one-file-system',
                 *[flag for pattern in EXCLUDES for flag in ('--exclude', pattern)], *sources]), 'copia')
    if after_backup:
        after_backup()
    checked(run(['check', '--read-data-subset=5%']), 'verificar integridad')
    if config['pruneManaged']:
        # Only snapshots intentionally generated by this installation carry its
        # random persistent tag. Other snapshots (including manual) are excluded.
        checked(run(['forget', '--tag', tag, '--keep-daily', '7', '--keep-weekly', '4',
                     '--keep-monthly', '6', '--prune']), 'retención del conjunto gestionado')


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


def set_status(configuration_id, state, message, success=False):
    target = STATE / 'backup-status.json'
    data = {'configurationId': configuration_id, 'state': state, 'message': message, 'lastAttempt': now(), 'lastSuccess': None}
    try:
        old = json.loads(target.read_text())
        if old.get('configurationId') == configuration_id:
            data['lastSuccess'] = old.get('lastSuccess')
    except (OSError, ValueError, AttributeError):
        pass
    if success:
        data['lastSuccess'] = now()
    fd, path = tempfile.mkstemp(prefix='.backup-status-', dir=STATE)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(data, stream, ensure_ascii=False)
            stream.write('\n')
            stream.flush()
            os.fchmod(stream.fileno(), 0o644)
            os.fsync(stream.fileno())
        os.replace(path, target)
    finally:
        if os.path.exists(path):
            os.unlink(path)


def open_lock(parent, name, owner=0):
    fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                 0o600, dir_fd=parent)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != owner
                or info.st_mode & 0o022 or info.st_nlink != 1):
            raise BackupError('El archivo de bloqueo no es seguro.')
        return fd
    except BaseException:
        os.close(fd)
        raise


def acquire_lock(fd, message, timeout=0):
    deadline = time.monotonic() + timeout
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise BackupError(message) from None
            time.sleep(min(2, remaining))


def run_backup(config):
    if os.geteuid() != 0:
        raise BackupError('La tarea programada debe ejecutarse como administrador.')
    configuration_id = config.get('configurationId')
    if not isinstance(configuration_id, str) or not re.fullmatch(r'[0-9a-f]{64}', configuration_id):
        raise BackupError('Identidad de configuración no válida.')
    state_fd = open_trusted_directory(STATE)
    backup_fd = common_fd = None
    try:
        # No other service acquires backup.lock. The updater/cleanup share
        # maintenance.lock, which must stay held while /etc/nixos is read.
        backup_fd = open_lock(state_fd, 'backup.lock')
        acquire_lock(backup_fd, 'Ya se está ejecutando otra copia.')
        try:
            common_fd = open_lock(state_fd, 'maintenance.lock')
            acquire_lock(common_fd, 'Copia aplazada: hay una actualización o un mantenimiento en curso.', timeout=60)
            # Never copy a configuration from an unreconciled update transaction.
            if (STATE / 'update.json').exists():
                raise BackupError('Copia aplazada: una transacción de actualización aún debe reconciliarse.')
            set_status(configuration_id, 'running', 'Comprobando destino y credenciales.')
            password_fd = open_secret(config['passwordFile'])
            try:
                environment = {}
                if config['repository'].startswith('/'):
                    if config.get('environmentFile'):
                        raise BackupError('Un destino local no admite credenciales remotas.')
                    with local_repository(config) as (repo, repo_fd, empty):
                        backup_to(repo, password_fd, repo_fd, empty, config, managed_tag())
                else:
                    repo = remote_uri(config['repository'])
                    if config.get('environmentFile'):
                        env_fd = open_secret(config['environmentFile'])
                        try:
                            environment = parse_environment(read_secret(env_fd))
                        finally:
                            os.close(env_fd)
                    backup_to(repo, password_fd, None, False, config, managed_tag(), environment)
            finally:
                os.close(password_fd)
            set_status(configuration_id, 'ok', 'Copia cifrada y comprobación completadas.', success=True)
        except BackupError as error:
            set_status(configuration_id, 'error', str(error))
            raise
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            set_status(configuration_id, 'error', 'No se pudo completar la comprobación del destino, credenciales o archivos.')
            raise BackupError('No se pudo completar la comprobación del destino, credenciales o archivos.') from None
    finally:
        if common_fd is not None:
            os.close(common_fd)
        if backup_fd is not None:
            os.close(backup_fd)
        os.close(state_fd)


def create_password():
    if os.geteuid() != 0:
        raise BackupError('Ejecuta la preparación de credenciales como administrador.')
    parent = open_trusted_directory(SECRET_DIR)
    try:
        if os.path.lexists(PASSWORD):
            raise BackupError('La contraseña ya existe; no se sustituirá.')
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            first = getpass.getpass('Contraseña nueva de Restic (no se muestra): ')
            second = getpass.getpass('Repítela: ')
        if len(first) < 12 or first != second or '\n' in first or '\r' in first or '\0' in first:
            raise BackupError('No coinciden o la contraseña no cumple los requisitos; no se ha guardado.')
        write_private_once(parent, PASSWORD.name, (first + '\n').encode('utf-8'))
        print('Credencial creada fuera del almacén Nix. Conserva una copia segura por separado.')
    except (KeyboardInterrupt, EOFError, getpass.GetPassWarning):
        print('Cancelado. No se ha sustituido ninguna credencial; comprueba el estado antes de reintentar.')
        return 1
    finally:
        os.close(parent)
    return 0


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='operation', required=True)
    run = sub.add_parser('run')
    run.add_argument('--config', required=True)
    sub.add_parser('password')
    args = parser.parse_args()
    try:
        if args.operation == 'password':
            return create_password()
        run_backup(json.loads(Path(args.config).read_text()))
        return 0
    except (BackupError, OSError, ValueError) as error:
        print(str(error) if isinstance(error, BackupError) else 'No se pudo leer la configuración o credencial.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
