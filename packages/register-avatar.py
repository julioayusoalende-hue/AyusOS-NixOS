#!/usr/bin/env python3
"""One-time user-session avatar registration. No privileged home writes."""
import json
import os
import pathlib
import pwd
import stat
import subprocess
import sys

SERVICE = 'org.freedesktop.Accounts'
USER = SERVICE + '.User'


def bus(*args):
    return subprocess.check_output(['busctl', '--system', '--timeout=10s', *args],
                                   text=True, timeout=15).strip()


def icon(path):
    data = json.loads(bus('--json=short', 'get-property', SERVICE, path, USER,
                          'IconFile'))['data']
    return data[0] if isinstance(data, list) else data


def stock_face(path, default):
    """Absent or byte-identical built-in avatar only; never follow a face symlink."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return True
    if not stat.S_ISREG(info.st_mode) or info.st_size != default.stat().st_size:
        return False
    try:
        with path.open('rb') as f:
            return f.read(default.stat().st_size + 1) == default.read_bytes()
    except OSError:
        return False


def register(default):
    uid = os.getuid()
    if uid == 0 or os.geteuid() != uid:
        return
    home = pathlib.Path(pwd.getpwuid(uid).pw_dir)
    if pathlib.Path(os.environ.get('HOME', '')) != home:
        return
    # State is user-owned and never created by a privileged process. An existing
    # marker (even a symlink) means do not reapply a user's deliberate choice.
    state = pathlib.Path(os.environ.get('XDG_STATE_HOME') or home / '.local/state') / 'ayusos'
    marker = state / 'avatar-initial-v1'
    if os.path.lexists(marker):
        return
    path = f'/org/freedesktop/Accounts/User{uid}'
    bus('call', SERVICE, '/org/freedesktop/Accounts', SERVICE, 'FindUserById', 'x', str(uid))
    face = home / '.face'
    # AccountsService returns an empty icon or the traditional ~/.face path.
    # Any other non-empty value is a user choice, including built-in gallery art.
    def unset():
        return (icon(path) in ('', str(face)) and stock_face(face, default)
                and stock_face(home / '.face.icon', default))
    if unset() and unset():
        bus('call', SERVICE, path, USER, 'SetIconFile', 's', str(default.resolve()))
        current = pathlib.Path(icon(path))
        if not current.is_file() or current.read_bytes() != default.read_bytes():
            raise RuntimeError('AccountsService did not register the default avatar')
    # Mark verified registration or deliberately preserved choice. No retry on
    # a later manual reset, and no marker yet if registration failed.
    state.mkdir(parents=True, exist_ok=True)
    try:
        with marker.open('x') as f:
            f.write('ayusos-avatar-v1\n')
    except FileExistsError:
        pass


if __name__ == '__main__':
    register(pathlib.Path(sys.argv[1]))
