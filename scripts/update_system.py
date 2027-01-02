"""Transactional next-boot updates from a locally pinned, signed testing channel."""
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
MAX_SEQUENCE = 2**63 - 1
ALLOWED = {'tree', 'jq', 'ncdu', 'ripgrep'}
LEGACY_CHANNEL = 'RC1-TESTING'
RC2_CHANNEL = 'RC2-TESTING'
CURRENT_CHANNEL = 'RC3-TESTING'
CHANNELS = {LEGACY_CHANNEL, RC2_CHANNEL, CURRENT_CHANNEL}
BASE_TESTS = ('uefi', 'luks2', 'rollback', 'two-disks', 'recovery-keep',
              'recovery-erase', 'resume', 'offline', 'bazaar', 'office')
RC2_TESTS = ('chromium-theme', 'auto-update', 'notification', 'external-backup')
RC2_KDE_TESTS = ('plasma-panel', 'plasma-animations', 'dolphin-defaults')
RC3_TESTS = ('printing', 'scanner', 'thunderbird-es', 'smb', 'flatpak-default-apps')
RC3_XFCE_TESTS = ('xfce-panel',)
NOTICE_STATUSES = {'pending', 'current', 'available', 'prepared-for-boot', 'applied', 'error'}
BOOT_ID = re.compile(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}')


class PowerUnavailable(Exception):
    pass


def on_ac_power():
    # systemd's AC-power check also regards desktops without a system battery
    # as AC powered. Failure to determine power state must not start a build.
    try:
        return subprocess.run(['systemd-ac-power'], check=False, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


def require_power():
    if not on_ac_power():
        raise PowerUnavailable('Actualización aplazada hasta conectar la alimentación.')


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


def verify_release(raw, signature, key, *, allow_pending=False, expected_channel=LEGACY_CHANNEL):
    if expected_channel not in CHANNELS:
        raise ValueError('Canal local no admitido.')
    if not 0 < len(raw) <= MAX_MANIFEST or not 0 < signature.stat().st_size <= MAX_SIGNATURE:
        raise ValueError('Tamaño de manifiesto o firma inválido.')
    subprocess.run(['openssl', 'dgst', '-sha256', '-verify', key, '-signature', signature],
                   input=raw, check=True)
    release = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
    freshness(release)
    if (release['channel'] != expected_channel or type(release['approved']) is not bool
            or not re.fullmatch('[a-f0-9]{40}', release['commit'])
            or type(release['sequence']) is not int or not 1 <= release['sequence'] <= MAX_SEQUENCE):
        raise ValueError('Publicación no válida para el canal local.')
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
        required = BASE_TESTS
        if expected_channel != LEGACY_CHANNEL:
            required += RC2_TESTS
            if desktop == 'kde':
                required += RC2_KDE_TESTS
        if expected_channel == CURRENT_CHANNEL:
            required += RC3_TESTS
            if desktop == 'xfce':
                required += RC3_XFCE_TESTS
        for test in required:
            if test not in image['tests']:
                raise ValueError('Falta una prueba requerida para este canal.')
            result = image['tests'][test]
            if (result['sha256'] != image['sha256'] or result['pass'] is not True
                    or not re.fullmatch('[a-f0-9]{64}', result['evidence'])):
                raise ValueError('Prueba ausente o de otra imagen.')
    return release


class Update:
    def __init__(self, source=Path('/etc/nixos'), state=Path('/var/lib/ayusos'),
                 profile=Path('/nix/var/nix/profiles/system'),
                 booted=Path('/run/booted-system'), *,
                 boot_id=Path('/proc/sys/kernel/random/boot_id'), channel=LEGACY_CHANNEL):
        if channel not in CHANNELS:
            raise ValueError('Canal local no admitido.')
        self.source, self.state, self.profile, self.booted = source, state, profile, booted
        self.channel, self.boot_id = channel, boot_id
        self.lock = source / 'flake.lock'
        self.managed = source / 'ayusos/config/managed-packages.json'
        # The maintenance lock/journal are shared, so unfinished RC1 work
        # can never be silently abandoned by RC2. Watermarks are independent.
        suffix = {LEGACY_CHANNEL: '', RC2_CHANNEL: '-rc2', CURRENT_CHANNEL: '-rc3'}[channel]
        self.journal = state / 'update.json'
        self.sequence = state / ('update-sequence' + suffix)
        self.cache = state / ('verified' + suffix + '.json')
        self.check = state / ('check' + suffix + '.json')
        self.prepared = state / ('prepared-system' + suffix + '.json')
        self.notice = state / 'update-notice.json'

    @staticmethod
    def resolved(path):
        try:
            return str(path.resolve(strict=True))
        except (OSError, RuntimeError):
            return None

    def boot_identity(self):
        try:
            value = self.boot_id.read_text().strip()
        except (OSError, UnicodeError):
            return None
        return value if BOOT_ID.fullmatch(value) else None

    def prepared_record(self):
        if not self.prepared.exists():
            return None
        record = json.loads(self.prepared.read_bytes())
        if (not isinstance(record, dict)
                or set(record) != {'channel', 'sequence', 'target', 'preparedAt', 'preparedBootId'}
                or record['channel'] != self.channel
                or type(record['sequence']) is not int or not 1 <= record['sequence'] <= MAX_SEQUENCE
                or type(record['preparedAt']) is not int
                or not isinstance(record['target'], str)
                or (record['preparedBootId'] is None and self.channel != LEGACY_CHANNEL)
                or (record['preparedBootId'] is not None
                    and (not isinstance(record['preparedBootId'], str)
                         or not BOOT_ID.fullmatch(record['preparedBootId'])))):
            raise ValueError('Registro de arranque preparado no válido.')
        return record

    def reboot_info(self):
        record = self.prepared_record()
        profile, booted = self.resolved(self.profile), self.resolved(self.booted)
        boot_id = self.boot_identity()
        # A reboot proposal is only meaningful in the same boot in which
        # this target was selected. A subsequent boot into another generation
        # may be an intentional GRUB rollback; never nag to retry the target.
        needed = bool(record and boot_id and boot_id == record['preparedBootId']
                      and profile == record['target'] and booted and booted != profile)
        if needed:
            # The notifier must verify this exact next-boot closure before
            # offering restart and again immediately before requesting it.
            # Expose only its SHA-256 identity, never the private store path.
            return dict(rebootNeeded=True, rebootSequence=record['sequence'],
                        rebootTarget=sha(os.fsencode(profile)))
        return dict(rebootNeeded=False)

    def boot_fallback(self):
        record = self.prepared_record()
        boot_id, booted = self.boot_identity(), self.resolved(self.booted)
        return bool(record and boot_id and record['preparedBootId']
                    and boot_id != record['preparedBootId'] and booted and booted != record['target'])

    def publish_notice(self, value, checked_at, sequence=None):
        # This is the entire world-readable interface. Never copy errors,
        # manifest, signature, store paths, or any other private state to it.
        if value not in NOTICE_STATUSES or type(checked_at) is not int:
            raise ValueError('Estado de notificación no admitido.')
        boot_id = self.boot_identity()
        try:
            reboot = self.reboot_info()
            if not boot_id or self.boot_fallback():
                value, reboot = 'error', dict(rebootNeeded=False)
        except (ValueError, KeyError, TypeError, OSError):
            value, reboot = 'error', dict(rebootNeeded=False)
        notice = dict(status=value, checkedAt=checked_at, **reboot)
        if boot_id:
            notice['bootId'] = boot_id
        if type(sequence) is int and 1 <= sequence <= MAX_SEQUENCE:
            notice['sequence'] = sequence
        atomic(self.notice, json.dumps(notice, separators=(',', ':')).encode(), 0o644)

    def status(self, value, **info):
        checked_at = int(time.time())
        atomic(self.check, json.dumps(dict(status=value, checkedAt=checked_at, **info)).encode())
        self.publish_notice(value, checked_at, info.get('sequence'))

    def refresh_notice(self):
        # Called at boot under the maintenance lock, even with no transaction
        # journal, so stale reboot recommendations disappear without network.
        if not self.check.exists():
            record = self.prepared_record()
            if record:
                if self.reboot_info()['rebootNeeded']:
                    value = 'prepared-for-boot'
                elif self.resolved(self.booted) == record['target']:
                    value = 'applied'
                else:
                    value = 'error'
                self.publish_notice(value, record['preparedAt'], record['sequence'])
            return
        previous = json.loads(self.check.read_bytes())
        value = previous['status']
        if value == 'prepared-for-boot' and not self.reboot_info()['rebootNeeded']:
            record = self.prepared_record()
            if record and self.resolved(self.booted) == record['target']:
                value = 'applied'
            else:
                value = 'error'
        # Retain the actual timestamp of the last network check.
        self.publish_notice(value, previous['checkedAt'], previous.get('sequence'))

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
        if data.get('channel', LEGACY_CHANNEL) != self.channel:
            raise ValueError('Transacción de otro canal pendiente. Debe recuperarse con el actualizador original.')
        origin_boot = data.get('preparedBootId')
        if self.channel != LEGACY_CHANNEL and (not isinstance(origin_boot, str)
                                                 or not BOOT_ID.fullmatch(origin_boot)):
            raise ValueError('Identidad del arranque original ausente en la transacción.')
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
            self.write_extra_configuration(data,'after')
            atomic(self.sequence, str(data['sequence']).encode())
            previous = self.prepared_record()
            # If a second approved transaction happens to build the same
            # generation, retain its original reboot-notice identity.
            if not previous or previous['target'] != data['new']:
                atomic(self.prepared, json.dumps(dict(channel=self.channel, target=data['new'],
                       sequence=data['sequence'], preparedAt=int(time.time()),
                       preparedBootId=origin_boot)).encode())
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
            self.write_extra_configuration(data,'before')
        self.journal.unlink()
        sync_dir(self.state)

    def validate_stage(self, old, new, generation):
        """Stable candidate adds identity validation; legacy channels unchanged."""

    def stage_configuration(self, stage):
        """Optional stable declarative additions before build."""

    def validate_configuration(self, stage):
        """Optional full source/staging validation; legacy unchanged."""

    def extra_journal_fields(self):
        return {}

    def write_extra_configuration(self, data, which):
        """Optional authenticated declarative file transaction."""

    def apply(self, candidate, sequence, *, managed=None, expected=None, release=None, require_ac=False):
        if require_ac:
            require_power()
        old = str(self.profile.resolve(strict=True))
        # NixOS exposes /run/booted-system as the closure actually booted.
        # Never stack atop an externally staged generation or stage if that
        # identity is missing or changes during our own transaction.
        enforce_boot_identity = require_ac and self.channel != LEGACY_CHANNEL
        booted, boot_id = self.resolved(self.booted), self.boot_identity()
        if enforce_boot_identity and (not boot_id or booted != old):
            raise ValueError('La identidad del arranque o la generación seleccionada no coincide.')
        generation = re.fullmatch(r'system-([0-9]+)-link', Path(os.readlink(self.profile)).name)
        if not generation:
            raise ValueError('Perfil de sistema no reconocido.')
        before = self.lock.read_bytes().decode()
        def unchanged():
            if enforce_boot_identity and (self.resolved(self.booted) != booted
                                          or self.boot_identity() != boot_id):
                raise ValueError('La identidad del sistema arrancado ha cambiado.')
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
            self.stage_configuration(stage)
            self.validate_configuration(stage)
            flake = 'path:' + str(stage) + '#ayusos'
            subprocess.run(['nixos-rebuild', 'build', '--flake', flake,
                            '--no-write-lock-file'], cwd=tmp, check=True)
            new = str((Path(tmp) / 'result').resolve(strict=True))
            self.validate_configuration(stage)
            self.validate_stage(old, new, generation[1])
            unchanged()
            if require_ac:
                require_power()
            if str(self.profile.resolve(strict=True)) != old:
                raise ValueError('Se modificó el sistema durante la compilación.')
            data = dict(old=old, new=new, generation=generation[1], before=before,
                        after=candidate, sequence=sequence, channel=self.channel,
                        preparedBootId=boot_id)
            if managed:
                data['managed'] = managed
            data.update(self.extra_journal_fields())
            self.save(data, 'prepared')
            try:
                if require_ac:
                    require_power()
                self.validate_configuration(stage)
                self.validate_stage(old, new, generation[1])
                self.save(data, 'activating')
                subprocess.run(['nixos-rebuild', 'boot', '--flake', flake,
                                '--no-write-lock-file'], cwd=tmp, check=True)
                if str(self.profile.resolve(strict=True)) != new:
                    raise ValueError('La generación de arranque no coincide con la compilada.')
                os.sync()
                unchanged()
                self.validate_configuration(stage)
                if require_ac:
                    require_power()
                atomic(self.lock, candidate.encode(), 0o644)
                if managed:
                    atomic(self.managed, managed[1].encode(), 0o644)
                self.write_extra_configuration(data,'after')
                if require_ac:
                    require_power()
                self.save(data, 'committed')
            except Exception:
                self.recover()
                raise
            self.recover()

    def update(self, key, config):
        info = {}
        try:
            self.recover()
            if self.channel != LEGACY_CHANNEL and (not self.boot_identity() or self.boot_fallback()):
                raise ValueError('Arranque no identificado o recuperación de generación anterior; no se actualiza.')
            if (config.get('channel', LEGACY_CHANNEL) != self.channel
                    or sha(key.read_bytes()) != config['keySha256']
                    or type(config['minSequence']) is not int or not 1 <= config['minSequence'] <= MAX_SEQUENCE
                    or type(config['autoApply']) is not bool):
                raise ValueError('Configuración local o clave incorrecta.')
            raw, signature = download(config['url'])
            with tempfile.TemporaryDirectory(dir=self.state) as tmp:
                sig = Path(tmp) / 'release.sig'
                sig.write_bytes(signature)
                release = verify_release(raw, sig, key, allow_pending=True,
                                         expected_channel=self.channel)
            seq = release['sequence']
            seen = json.loads(self.cache.read_bytes()) if self.cache.exists() else None
            applied = int(self.sequence.read_text()) if self.sequence.exists() else 0
            if (seq < max(config['minSequence'], applied)
                    or (seen and (seen.get('channel', LEGACY_CHANNEL) != self.channel
                                  or seq < seen['sequence'] or time.time() < seen['observedAt']
                                  or (seq == seen['sequence'] and sha(raw) != seen['sha256'])))):
                raise ValueError('Secuencia anterior, reloj atrasado o versión reutilizada.')
            info = dict(sequence=seq, expiresAt=release['expiresAt'], commit=release['commit'])
            # Publish both files and the anti-rollback watermark in one rename.
            atomic(self.cache, json.dumps(dict(channel=self.channel, sequence=seq, sha256=sha(raw),
                  observedAt=int(time.time()), manifest=base64.b64encode(raw).decode(),
                  signature=base64.b64encode(signature).decode())).encode())
            if not release['approved']:
                self.status('pending', **info)
                return
            if seq == applied:
                self.check_managed_path()
                if (json.loads(self.lock.read_bytes())['nodes']['nixpkgs']['locked'] != release['nixpkgs']
                        or self.managed.read_text() != package_data(release)):
                    raise ValueError('La configuración local ya no corresponde a la secuencia registrada.')
                record = self.prepared_record()
                if self.reboot_info()['rebootNeeded']:
                    self.status('prepared-for-boot', **info)
                elif record and record['sequence'] == seq:
                    if self.resolved(self.booted) != record['target']:
                        # Preserve a deliberate rollback/manual generation change.
                        # Never automatically reinstall an already applied sequence.
                        raise ValueError('La generación preparada ya no está seleccionada.')
                    self.status('applied', **info)
                else:
                    # An identical approved configuration can be recorded
                    # without ever building or selecting a new generation.
                    self.status('current', **info)
                return
            self.check_managed_path()
            before = self.lock.read_bytes().decode()
            lock = json.loads(before)
            node = lock['nodes']['nixpkgs']
            old = node['locked']
            packages = self.managed.read_bytes().decode()
            target = package_data(release)
            matches = old == release['nixpkgs'] and packages == target
            if not matches and (old['rev'] != release['previous']
                    or old['lastModified'] > release['nixpkgs']['lastModified']
                    or (old['rev'] == release['nixpkgs']['rev'] and old != release['nixpkgs'])
                    or sha(packages.encode()) != release['managed']['previousSha256']):
                raise ValueError('Base diferente o ajustes locales modificados.')
            record = self.prepared_record()
            if record and self.resolved(self.profile) == record['target']:
                booted = self.resolved(self.booted)
                if booted is None:
                    raise ValueError('No se pudo determinar la generación arrancada.')
                if booted != record['target']:
                    # Wait for the user to reboot; no stacking of new signed
                    # revisions, no replacement of the earlier reboot identity.
                    self.status('available', **info)
                    return
            if matches:
                atomic(self.sequence, str(seq).encode())
                self.status('current', **info)
                return
            if not config['autoApply']:
                self.status('available', **info)
                return
            if self.channel != LEGACY_CHANNEL:
                profile = self.resolved(self.profile)
                booted = self.resolved(self.booted)
                if not profile or not booted:
                    raise ValueError('No se pudo determinar el perfil o la generación arrancada.')
                if profile != booted:
                    # An administrator may have selected a different next
                    # boot outside AyusOS. Never supersede that selection.
                    self.status('available', **info)
                    return
            node['locked'] = release['nixpkgs']
            try:
                self.apply(json.dumps(lock, indent=2) + '\n', seq,
                           managed=(packages, target), expected=before, release=release,
                           require_ac=True)
            except PowerUnavailable:
                self.status('available', **info)
                return
            record = self.prepared_record()
            self.status('applied' if record and self.resolved(self.booted) == record['target']
                        else 'prepared-for-boot', **info)
        except Exception as error:
            self.status('error', reason=type(error).__name__, **info)
            raise


if __name__ == '__main__':
    if Path('/etc/ayusos/live').exists():
        raise SystemExit('Las actualizaciones del sistema instalado no se ejecutan en modo Live.')
    updater = Update(channel=CURRENT_CHANNEL)
    if sys.argv[1:] == ['--recover']:
        try:
            updater.recover()
            updater.refresh_notice()
        except Exception as error:
            updater.status('error', reason=type(error).__name__)
            raise
    elif not sys.argv[1:]:
        try:
            config = json.loads(Path('/etc/ayusos/testing-channel.json').read_bytes())
        except Exception as error:
            updater.status('error', reason=type(error).__name__)
            raise
        updater.update(Path('/etc/ayusos/update-public.pem'), config)
    else:
        raise SystemExit('Argumento no admitido.')
