"""One poll of the root-owned backup status from the existing desktop watcher.

No background process, privilege change, backup action or network operation.
"""
import json
import os
from pathlib import Path
import re
import stat
import tempfile

CONFIG = Path('/etc/ayusos/backup-public.json')
STATUS = Path('/var/lib/ayusos/backup-status.json')
MAX_BYTES = 4096
HEX_ID = re.compile(r'^[0-9a-f]{64}$')
_VOLATILE_SEEN = {}  # Avoid notification loops if the state path is temporarily unwritable.


def _read_fd(fd):
    data = b''
    while len(data) <= MAX_BYTES:
        part = os.read(fd, MAX_BYTES + 1 - len(data))
        if not part:
            return json.loads(data)
        data += part
    raise ValueError('oversized state')


def read_root_status(path=STATUS, owner=0):
    parent = fd = None
    try:
        parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        directory = os.fstat(parent)
        if directory.st_uid != owner or directory.st_mode & 0o022:
            return None
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=parent)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != owner or
                stat.S_IMODE(info.st_mode) != 0o644 or not 0 < info.st_size <= MAX_BYTES):
            return None
        data = _read_fd(fd)
        if (type(data) is not dict or set(data) != {'configurationId', 'state', 'message', 'lastAttempt', 'lastSuccess'}
                or type(data['configurationId']) is not str or not HEX_ID.fullmatch(data['configurationId'])
                or data['state'] not in ('running', 'ok', 'error')
                or type(data['message']) is not str or len(data['message']) > 512
                or type(data['lastAttempt']) is not str or len(data['lastAttempt']) > 64
                or (data['lastSuccess'] is not None and (type(data['lastSuccess']) is not str or len(data['lastSuccess']) > 64))
                or (data['state'] == 'ok' and data['lastSuccess'] is None)):
            return None
        return data
    except (OSError, ValueError, UnicodeError, RecursionError, TypeError):
        return None
    finally:
        if fd is not None:
            os.close(fd)
        if parent is not None:
            os.close(parent)


def read_config(path=CONFIG, owner=0):
    # NixOS environment.etc files are root-owned symlinks to the Nix store.
    fd = None
    try:
        # The administrator-owned /etc/ayusos directory is the trust anchor.
        # Do not reject a valid target merely because /nix/store itself is
        # sticky and writable by the Nix build group.
        parent = path.parent.stat()
        if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != owner or parent.st_mode & 0o022:
            return None
        actual = path.resolve(strict=True)
        fd = os.open(actual, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != owner or
                info.st_mode & 0o022 or not 0 < info.st_size <= MAX_BYTES):
            return None
        data = _read_fd(fd)
        if (type(data) is not dict or type(data.get('enabled')) is not bool
                or type(data.get('configurationId')) is not str or not HEX_ID.fullmatch(data['configurationId'])):
            return None
        return data
    except (OSError, ValueError, UnicodeError, RecursionError, TypeError):
        return None
    finally:
        if fd is not None:
            os.close(fd)


def user_state_path():
    base = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state')
    if not base.is_absolute():
        base = Path.home() / '.local/state'
    return base / 'ayusos/backup-notice.json'


def read_seen(path):
    fd = None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or
                info.st_mode & 0o077 or not 0 < info.st_size <= MAX_BYTES):
            return None
        data = _read_fd(fd)
        if (type(data) is dict and set(data) == {'configurationId', 'state'}
                and type(data['configurationId']) is str and HEX_ID.fullmatch(data['configurationId'])
                and data['state'] in ('ok', 'error')):
            return data
    except (OSError, ValueError, UnicodeError, RecursionError, TypeError):
        pass
    finally:
        if fd is not None:
            os.close(fd)
    return None


def save_seen(path, seen):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            json.dump(seen, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def poll_backup_notice(notify, config_path=CONFIG, status_path=STATUS, seen_path=None, owner=0):
    """Return whether a new notification was sent; callback must report success."""
    path = seen_path if seen_path is not None else user_state_path()
    config = read_config(config_path, owner)
    if config is None:
        return False
    if not config['enabled']:
        # Never report old attempts when a backup destination is disabled.
        _VOLATILE_SEEN.pop(path, None)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return False
    status = read_root_status(status_path, owner)
    if (status is None or status['state'] == 'running'
            or status['configurationId'] != config['configurationId']):
        return False
    new = {'configurationId': status['configurationId'], 'state': status['state']}
    old = _VOLATILE_SEEN.get(path) or read_seen(path)
    if old == new:
        return False
    if new['state'] == 'error':
        title = 'Copia de seguridad incompleta'
        body = 'La copia externa no ha finalizado correctamente. Comprueba el disco o destino en «Copias de seguridad de AyusOS».'
    else:
        restored = old is not None and old['configurationId'] == new['configurationId'] and old['state'] == 'error'
        title = 'Copia de seguridad recuperada' if restored else 'Primera copia de seguridad verificada'
        body = 'La copia externa cifrada y su comprobación han terminado correctamente.'
    # Notification contents are fixed; never interpolate root diagnostic text.
    if not notify(title, body):
        return False
    try:
        save_seen(path, new)
        _VOLATILE_SEEN.pop(path, None)
    except OSError:
        # Do not spam every tick if preferences cannot currently be stored.
        _VOLATILE_SEEN[path] = new
    return True
