"""Transactional next-boot updates. Only consume verified RC1 TESTING releases."""
import base64
import hashlib
import http.client
import json
import signal
import ssl
import time
from urllib.parse import urlsplit
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def sync_dir(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic(path, data, mode=0o600):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.ayusos-')
    try:
        with os.fdopen(fd, 'wb') as f:
            os.fchmod(fd, mode)
            f.write(data)
            f.flush()
            os.fsync(fd)
        os.replace(tmp, path)
        sync_dir(path.parent)
    finally:
        Path(tmp).unlink(missing_ok=True)


MAX_MANIFEST = 256 * 1024
MAX_SIGNATURE = 8192
MAX_AGE = 7 * 86400
ALLOWED = {'tree', 'jq', 'ncdu', 'ripgrep'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError('Campo duplicado en el manifiesto.')
    return result


def freshness(release):
    start, end = release['issuedAt'], release['expiresAt']
    if (type(start) is not int or type(end) is not int
            or not start <= time.time() < end or end - start > MAX_AGE):
        raise ValueError('Entrega caducada, futura o con vigencia excesiva.')


def package_data(release):
    spec = release['managed']
    names = spec['packages']
    if (set(spec) != {'packages', 'previousSha256', 'sha256'}
            or not isinstance(names, list) or not all(isinstance(n, str) and n in ALLOWED for n in names)
            or names != sorted(set(names)) or not re.fullmatch('[a-f0-9]{64}', spec['previousSha256'])):
        raise ValueError('Cambio de software fuera del catálogo autorizado.')
    text = json.dumps(names, separators=(',', ':')) + '\n'
    if sha(text.encode()) != spec['sha256']:
        raise ValueError('El hash del catálogo no coincide.')
    return text


def fetch(url, name, limit):
    # No proxy, redirects, cookies or manifest-selected URLs.
    if not re.fullmatch(r'https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~-]+)*', url):
        raise ValueError('URL del canal no válida.')
    base = urlsplit(url)
    if any(p in ('.', '..') for p in base.path.split('/')) or base.port == 0:
        raise ValueError('Ruta del canal no válida.')
    conn = http.client.HTTPSConnection(base.hostname, base.port, timeout=15,
                                       context=ssl.create_default_context())
    try:
        conn.request('GET', base.path + '/' + name, headers={'Cache-Control': 'no-cache'})
        response = conn.getresponse()
        size = response.getheader('Content-Length')
        if response.status != 200 or (size is not None and not 0 < int(size) <= limit):
            raise ValueError('Respuesta HTTPS no admitida.')
        body = response.read(limit + 1)
        if not 0 < len(body) <= limit or (size is not None and len(body) != int(size)):
            raise ValueError('Descarga truncada o demasiado grande.')
        return body
    finally:
        conn.close()


def download(url):
    # Also bound total time if the peer keeps sending very small chunks.
    def expired(*_):
        raise TimeoutError('Tiempo de descarga agotado.')
    previous = signal.signal(signal.SIGALRM, expired)
    signal.alarm(60)
    try:
        return fetch(url, 'release.json', MAX_MANIFEST), fetch(url, 'release.sig', MAX_SIGNATURE)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def verify_release(raw, signature, key, allow_pending=False):
    if not 0 < len(raw) <= MAX_MANIFEST or not 0 < signature.stat().st_size <= MAX_SIGNATURE:
        raise ValueError('Tamaño de manifiesto o firma inválido.')
    subprocess.run(['openssl', 'dgst', '-sha256', '-verify', key, '-signature', signature],
                   input=raw, check=True)
    release = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
    freshness(release)
    if (release['channel'] != 'RC1-TESTING' or type(release['approved']) is not bool
            or not re.fullmatch('[a-f0-9]{40}', release['commit'])
            or type(release['sequence']) is not int or release['sequence'] < 1):
        raise ValueError('Publicación no aprobada para RC1 TESTING.')
    if set(release) - {'channel', 'approved', 'commit', 'sequence', 'issuedAt', 'expiresAt',
                       'previous', 'nixpkgs', 'managed', 'images'}:
        raise ValueError('Campos no admitidos en la entrega.')
    if not release['approved']:
        if allow_pending:
            return release
        raise ValueError('Aprobación pendiente.')
    package_data(release)
    locked = release['nixpkgs']
    if (type(locked['lastModified']) is not int or locked['type'] != 'github' or locked['owner'] != 'NixOS' or locked['repo'] != 'nixpkgs'
            or set(locked) != {'type', 'owner', 'repo', 'rev', 'narHash', 'lastModified'}
            or not re.fullmatch('[a-f0-9]{40}', locked['rev'])
            or not re.fullmatch('[a-f0-9]{40}', release['previous'])
            or not re.fullmatch(r'sha256-[a-zA-Z0-9+/]{43}=', locked['narHash'])):
        raise ValueError('Origen de Nixpkgs no válido.')
    for desktop in ('kde', 'xfce'):
        image = release['images'][desktop]
        if not re.fullmatch('[a-f0-9]{64}', image['sha256']):
            raise ValueError('Falta el hash de la ISO.')
        for test in ('uefi', 'luks2', 'rollback', 'two-disks', 'recovery-keep',
                     'recovery-erase', 'resume', 'offline', 'bazaar', 'office'):
            result = image['tests'][test]
            if (result['sha256'] != image['sha256'] or result['pass'] is not True
                    or not re.fullmatch('[a-f0-9]{64}', result['evidence'])):
                raise ValueError('Prueba ausente o de otra imagen.')
    return release


class Update:
    def __init__(self, source=Path('/etc/nixos'), state=Path('/var/lib/ayusos'),
                 profile=Path('/nix/var/nix/profiles/system')):
        self.source, self.state, self.profile = source, state, profile
        self.lock = source / 'flake.lock'
        self.managed = source / 'ayusos/config/managed-packages.json'
        self.journal = state / 'update.json'
        self.sequence = state / 'update-sequence'

    def check_managed_path(self):
        for path in (self.lock, self.managed):
            if path.resolve(strict=True) != path or not path.is_file():
                raise ValueError('Ruta de configuración no admitida.')

    def save(self, data, phase):
        data['phase'] = phase
        atomic(self.journal, json.dumps(data).encode())

    def recover(self):
        if not self.journal.exists():
            return
        data = json.loads(self.journal.read_bytes())
        phase = data['phase']
        if phase not in ('prepared', 'activating', 'committed'):
            raise ValueError('Fase de actualización desconocida.')
        current = str(self.profile.resolve(strict=True))
        if (current not in (data['old'], data['new'])
                or self.lock.read_bytes().decode() not in (data['before'], data['after'])):
            raise ValueError('Cambios externos durante la actualización. Se conserva el registro.')
        if 'managed' in data:
            self.check_managed_path()
            if self.managed.read_bytes().decode() not in data['managed']:
                raise ValueError('El catálogo local cambió durante la operación.')
        if phase == 'committed':
            if current != data['new']:
                raise ValueError('El perfil no coincide con la generación confirmada.')
            atomic(self.lock, data['after'].encode(), 0o644)
            if 'managed' in data:
                atomic(self.managed, data['managed'][1].encode(), 0o644)
            atomic(self.sequence, str(data['sequence']).encode())
        else:
            if phase == 'activating':
                # A failed boot command may already have modified GRUB.
                if current != data['old']:
                    subprocess.run(['nix-env', '--profile', self.profile, '--switch-generation',
                                    data['generation']], check=True)
                if str(self.profile.resolve(strict=True)) != data['old']:
                    raise ValueError('No se pudo restaurar el perfil original.')
                subprocess.run([data['old'] + '/bin/switch-to-configuration', 'boot'], check=True)
                os.sync()
            atomic(self.lock, data['before'].encode(), 0o644)
            if 'managed' in data:
                atomic(self.managed, data['managed'][0].encode(), 0o644)
        self.journal.unlink()
        sync_dir(self.state)

    def apply(self, candidate, sequence, *, managed=None, expected=None, release=None):
        old = str(self.profile.resolve(strict=True))
        generation = re.fullmatch(r'system-([0-9]+)-link', Path(os.readlink(self.profile)).name)
        if not generation:
            raise ValueError('Perfil de sistema no reconocido.')
        before = self.lock.read_bytes().decode()
        def unchanged():
            if managed:
                self.check_managed_path()
                if self.managed.read_bytes().decode() != managed[0]:
                    raise ValueError('El catálogo local ha cambiado.')
            if self.lock.read_bytes().decode() != before or (expected is not None and before != expected):
                raise ValueError('El lock local ha cambiado.')
            if release:
                freshness(release)

        unchanged()
        with tempfile.TemporaryDirectory(dir=self.state) as tmp:
            stage = Path(tmp) / 'config'
            shutil.copytree(self.source, stage, symlinks=True)
            atomic(stage / 'flake.lock', candidate.encode(), 0o644)
            if managed:
                atomic(stage / self.managed.relative_to(self.source), managed[1].encode(), 0o644)
            flake = 'path:' + str(stage) + '#ayusos'
            subprocess.run(['nixos-rebuild', 'build', '--flake', flake,
                            '--no-write-lock-file'], cwd=tmp, check=True)
            new = str((Path(tmp) / 'result').resolve(strict=True))
            unchanged()
            if str(self.profile.resolve(strict=True)) != old:
                raise ValueError('Se modificó el sistema durante la compilación.')
            data = dict(old=old, new=new, generation=generation[1], before=before,
                        after=candidate, sequence=sequence)
            if managed:
                data['managed'] = managed
            self.save(data, 'prepared')
            try:
                self.save(data, 'activating')
                subprocess.run(['nixos-rebuild', 'boot', '--flake', flake,
                                '--no-write-lock-file'], cwd=tmp, check=True)
                if str(self.profile.resolve(strict=True)) != new:
                    raise ValueError('La generación de arranque no coincide con la compilada.')
                os.sync()
                unchanged()
                atomic(self.lock, candidate.encode(), 0o644)
                if managed:
                    atomic(self.managed, managed[1].encode(), 0o644)
                self.save(data, 'committed')
            except Exception:
                self.recover()
                raise
            self.recover()

    def update(self, key, config):
        def status(value, **info):
            atomic(self.state / 'check.json', json.dumps(dict(
                status=value, checkedAt=int(time.time()), **info)).encode())
        try:
            if (sha(key.read_bytes()) != config['keySha256']
                    or type(config['minSequence']) is not int or config['minSequence'] < 1
                    or type(config['autoApply']) is not bool):
                raise ValueError('Configuración local o clave incorrecta.')
            raw, signature = download(config['url'])
            with tempfile.TemporaryDirectory(dir=self.state) as tmp:
                sig = Path(tmp) / 'release.sig'
                sig.write_bytes(signature)
                release = verify_release(raw, sig, key, allow_pending=True)
            seq = release['sequence']
            info = dict(sequence=seq, expiresAt=release['expiresAt'], commit=release['commit'])
            cache = self.state / 'verified.json'
            seen = json.loads(cache.read_bytes()) if cache.exists() else None
            applied = int(self.sequence.read_text()) if self.sequence.exists() else 0
            if (seq < max(config['minSequence'], applied)
                    or (seen and (seq < seen['sequence'] or time.time() < seen['observedAt']
                                  or (seq == seen['sequence'] and sha(raw) != seen['sha256'])))):
                raise ValueError('Secuencia anterior, reloj atrasado o versión reutilizada.')
            # Publish both files and the anti-rollback watermark in one rename.
            atomic(cache, json.dumps(dict(sequence=seq, sha256=sha(raw), observedAt=int(time.time()),
                  manifest=base64.b64encode(raw).decode(), signature=base64.b64encode(signature).decode())).encode())
            if not release['approved']:
                status('pending', **info)
                return
            if seq == applied:
                status('applied', **info)
                return
            self.check_managed_path()
            before = self.lock.read_bytes().decode()
            lock = json.loads(before)
            node = lock['nodes']['nixpkgs']
            old = node['locked']
            packages = self.managed.read_bytes().decode()
            target = package_data(release)
            if old == release['nixpkgs'] and packages == target:
                atomic(self.sequence, str(seq).encode())
                status('current', **info)
                return
            if (old['rev'] != release['previous']
                    or old['lastModified'] > release['nixpkgs']['lastModified']
                    or (old['rev'] == release['nixpkgs']['rev'] and old != release['nixpkgs'])
                    or sha(packages.encode()) != release['managed']['previousSha256']):
                raise ValueError('Base diferente o ajustes locales modificados.')
            if not config['autoApply']:
                status('available', **info)
                return
            node['locked'] = release['nixpkgs']
            self.apply(json.dumps(lock, indent=2) + '\n', seq,
                       managed=(packages, target), expected=before, release=release)
            status('prepared-for-boot', **info)
        except Exception as error:
            status('error', reason=type(error).__name__)
            raise


if __name__ == '__main__':
    updater = Update()
    updater.recover()
    if sys.argv[1:] != ['--recover']:
        updater.update(Path('/etc/ayusos/update-public.pem'),
                       json.loads(Path('/etc/ayusos/testing-channel.json').read_bytes()))
