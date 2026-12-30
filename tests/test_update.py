import json
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import update_system as update
from verify_testing import verify


class Cut(BaseException):
    pass


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.old = root / 'old'
        self.new = root / 'new'
        self.u = update.Update(root / 'config', root / 'state', root / 'system')
        for d in [self.old, self.new, self.u.source, self.u.state]:
            d.mkdir()
        self.u.lock.write_text('old')
        for i, d in enumerate([self.old, self.new], 1):
            (root / f'system-{i}-link').symlink_to(d)
        self.u.profile.symlink_to('system-1-link')
        self.boot = self.old
        self.fail = None
        self.patcher = patch.object(update.subprocess, 'run', side_effect=self.run_cmd)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        sync = patch.object(update.os, 'sync')
        sync.start()
        self.addCleanup(sync.stop)

    def select(self, n):
        self.u.profile.unlink()
        self.u.profile.symlink_to(f'system-{n}-link')

    def run_cmd(self, args, **kwargs):
        if args[:2] == ['nixos-rebuild', 'build']:
            if self.fail == 'build':
                raise OSError()
            (Path(kwargs['cwd']) / 'result').symlink_to(self.new)
        elif args[:2] == ['nixos-rebuild', 'boot']:
            if self.fail == 'before':
                raise OSError()
            self.select(2)
            if self.fail == 'profile':
                raise OSError()
            self.boot = self.new
            if self.fail == 'boot':
                raise OSError()
            if self.fail == 'cut':
                raise Cut()
        elif args[0] == 'nix-env':
            self.assertEqual(args[-1], '1')
            self.select(1)
        elif args == [str(self.old) + '/bin/switch-to-configuration', 'boot']:
            self.boot = self.old
        else:
            raise AssertionError(args)

    def check(self, expected):
        self.assertEqual(self.u.profile.resolve(), expected)
        self.assertEqual(self.boot, expected)
        self.assertEqual(self.u.lock.read_text(), expected.name)
        self.assertFalse(self.u.journal.exists())

    def test_success(self):
        self.u.apply('new', 2)
        self.check(self.new)
        self.assertEqual(self.u.sequence.read_text(), '2')

    def test_recover_failures(self):
        for self.fail in ('build', 'before', 'profile', 'boot'):
            with self.assertRaises(OSError):
                self.u.apply('new', 2)
            self.check(self.old)

    def test_lock_write_failure(self):
        atomic = update.atomic
        def write(path, data, *args):
            if path == self.u.lock and data == b'new':
                raise OSError('full')
            atomic(path, data, *args)
        with patch.object(update, 'atomic', side_effect=write), self.assertRaises(OSError):
            self.u.apply('new', 2)
        self.check(self.old)

    def test_restart_after_profile_change_and_failed_rollback(self):
        self.fail = 'cut'
        with self.assertRaises(Cut):
            self.u.apply('new', 2)
        with patch.object(update.subprocess, 'run', side_effect=OSError), self.assertRaises(OSError):
            self.u.recover()
        self.assertTrue(self.u.journal.exists())
        self.u.recover()
        self.check(self.old)

    def test_cut_after_each_durable_phase(self):
        save = self.u.save
        for phase in ('prepared', 'activating', 'committed'):
            def persist(data, name):
                save(data, name)
                if name == phase:
                    raise Cut()
            with patch.object(self.u, 'save', side_effect=persist), self.assertRaises(Cut):
                self.u.apply('new', 2)
            self.u.recover()
            self.check(self.new if phase == 'committed' else self.old)

    def test_external_profile_is_not_overwritten(self):
        self.fail = 'cut'
        with self.assertRaises(Cut):
            self.u.apply('new', 2)
        foreign = self.u.state / 'manual'
        foreign.mkdir()
        self.u.profile.unlink()
        self.u.profile.symlink_to(foreign)
        with self.assertRaises(ValueError):
            self.u.recover()
        self.assertTrue(self.u.journal.exists())
        self.assertEqual(self.u.profile.resolve(), foreign)

    def test_cut_after_rename(self):
        atomic = update.atomic
        def write(path, data, *args):
            atomic(path, data, *args)
            if path == self.u.lock:
                raise Cut()
        with patch.object(update, 'atomic', side_effect=write), self.assertRaises(Cut):
            self.u.apply('new', 2)
        self.u.recover()
        self.check(self.old)


    def test_interrupted_catalog_write_preserves_local_settings(self):
        self.u.managed.parent.mkdir(parents=True)
        self.u.managed.write_text('[]\n')
        hardware = self.u.source / 'hardware-configuration.nix'
        hardware.write_text('local')
        atomic = update.atomic
        def write(path, data, *args):
            if path == self.u.managed:
                raise Cut()
            atomic(path, data, *args)
        with patch.object(update, 'atomic', side_effect=write), self.assertRaises(Cut):
            self.u.apply('new', 3, managed=('[]\n', '["jq"]\n'), expected='old')
        self.assertEqual(self.u.lock.read_text(), 'new')
        self.u.recover()
        self.check(self.old)
        self.assertEqual(self.u.managed.read_text(), '[]\n')
        self.assertEqual(hardware.read_text(), 'local')
        self.u.apply('new', 3, managed=('[]\n', '["jq"]\n'), expected='old')
        self.check(self.new)
        self.assertEqual(self.u.managed.read_text(), '["jq"]\n')
        self.assertEqual(hardware.read_text(), 'local')


class TransportTests(unittest.TestCase):
    def test_https_only_bounded_no_redirect(self):
        with patch.object(update.http.client, 'HTTPSConnection') as connect, \
                patch.object(update.ssl, 'create_default_context'):
            for url in ('http://example.invalid', 'https://a@b', 'https://a/../b', 'https://a/?x'):
                with self.assertRaises(ValueError):
                    update.fetch(url, 'release.json', 8)
            connect.assert_not_called()
            connection = connect.return_value
            response = connection.getresponse.return_value
            for code, size, data in [(302, '2', b'{}'), (200, '9', b'123456789'),
                                     (200, None, b'123456789'), (200, '8', b'{}')]:
                response.status = code
                response.getheader.return_value = size
                response.read.return_value = data
                with self.assertRaises(ValueError):
                    update.fetch('https://example.invalid/testing', 'release.json', 8)
            self.assertEqual(connection.request.call_count, 4)
            self.assertEqual(connection.close.call_count, 4)
            response.getheader.return_value = '2'
            self.assertEqual(update.fetch('https://example.invalid/testing', 'release.json', 8), b'{}')
            self.assertEqual(connection.request.call_args.args, ('GET', '/testing/release.json'))

    def test_no_remote_nix_or_unlisted_package(self):
        for names in [['../../hardware-configuration.nix'], ['curl'], ['tree', 'tree']]:
            with self.assertRaises(ValueError):
                update.package_data({'managed': {'packages': names, 'sha256': '0'*64,
                                                 'previousSha256': '0'*64}})


class GateTests(unittest.TestCase):
    def test_exact_images_and_signature(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            private, public = root / 'key', root / 'public'
            subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-out', private],
                           stderr=subprocess.PIPE, check=True)
            subprocess.run(['openssl', 'pkey', '-in', private, '-pubout', '-out', public], check=True)
            lock = (Path(__file__).resolve().parents[1] / 'flake.lock').read_bytes()
            locked = json.loads(lock)['nodes']['nixpkgs']['locked']
            managed = (Path(__file__).resolve().parents[1] / 'config/managed-packages.json').read_bytes()
            checksum = hashlib.sha256(managed).hexdigest()
            release = dict(issuedAt=int(time.time()) - 10, expiresAt=int(time.time()) + 600,
                           managed=dict(packages=json.loads(managed), previousSha256=checksum, sha256=checksum),
                           channel='RC1-TESTING', approved=True, commit='a'*40, sequence=2,
                           previous='d'*40, nixpkgs=locked, images={})
            (root / 'evidence').mkdir()
            proof = hashlib.sha256(b'report').hexdigest()
            report = root / 'evidence' / proof
            report.write_bytes(b'report')
            for de in ('kde', 'xfce'):
                directory = root / ('ayusos-RC1-TESTING-' + de)
                directory.mkdir()
                image = directory / 'image.iso'
                image.write_text(de)
                (directory / 'COMMIT').write_text(release['commit'])
                (directory / 'flake.lock').write_bytes(lock)
                (directory / 'managed-packages.json').write_bytes(managed)
                digest = hashlib.sha256(de.encode()).hexdigest()
                tests = {k: {'pass': True, 'sha256': digest, 'evidence': proof}
                         for k in ('uefi', 'luks2', 'rollback', 'two-disks', 'recovery-keep',
                                   'recovery-erase', 'resume', 'offline', 'bazaar', 'office')}
                release['images'][de] = dict(sha256=digest, tests=tests)
            manifest = root / 'release.json'
            def sign():
                manifest.write_text(json.dumps(release))
                subprocess.run(['openssl', 'dgst', '-sha256', '-sign', private,
                                '-out', root / 'release.sig', manifest], check=True)
            def gate():
                verify(root, root, public, release['commit'])
            sign()
            gate()
            # The existing disposable signature fixture also exercises the client.
            u = update.Update(root / 'system', root / 'state', root / 'profile')
            u.state.mkdir()
            u.managed.parent.mkdir(parents=True)
            u.managed.write_bytes(managed)
            base = json.loads(lock)
            base['nodes']['nixpkgs']['locked']['rev'] = release['previous']
            u.lock.write_text(json.dumps(base))
            original = u.lock.read_bytes()
            cfg = dict(url='https://example.invalid/testing', minSequence=2,
                       keySha256=update.sha(public.read_bytes()), autoApply=False)
            def receive(**changes):
                with patch.object(update, 'download', return_value=(
                        manifest.read_bytes(), (root / 'release.sig').read_bytes())):
                    u.update(public, cfg | changes)
                return json.loads((u.state / 'check.json').read_text())['status']
            with patch.object(u, 'apply') as apply:
                self.assertEqual(receive(), 'available')
                cached = (u.state / 'verified.json').read_bytes()
                with patch.object(update, 'download', side_effect=OSError('offline')), self.assertRaises(OSError):
                    u.update(public, cfg | {'autoApply': True})
                self.assertEqual(json.loads((u.state / 'check.json').read_text())['status'], 'error')
                with self.assertRaises(ValueError):
                    receive(keySha256='0'*64)
                manifest.write_bytes(manifest.read_bytes() + b' ')
                with self.assertRaises(subprocess.CalledProcessError):
                    receive(autoApply=True)
                release['expiresAt'] = int(time.time()) - 1
                sign()
                with self.assertRaises(ValueError):
                    receive(autoApply=True)
                self.assertEqual((u.state / 'verified.json').read_bytes(), cached)
                release.update(expiresAt=int(time.time()) + 600, sequence=4, approved=False)
                sign()
                self.assertEqual(receive(autoApply=True), 'pending')
                for seq in (3, 4):
                    release.update(sequence=seq, approved=True)
                    sign()
                    with self.assertRaises(ValueError):
                        receive(autoApply=True)
                release.update(sequence=5)
                sign()
                u.managed.write_text('["local"]\n')
                with self.assertRaises(ValueError):
                    receive(autoApply=True)
                self.assertEqual(u.managed.read_text(), '["local"]\n')
                apply.assert_not_called()
                u.managed.write_bytes(managed)
                self.assertEqual(receive(autoApply=True), 'prepared-for-boot')
                apply.assert_called_once()
                self.assertEqual(json.loads(apply.call_args.args[0])['nodes']['nixpkgs']['locked'], locked)
                self.assertEqual(u.lock.read_bytes(), original)
            release.update(sequence=2)
            sign()
            image.write_text('other')
            with self.assertRaises(ValueError):
                gate()
            image.write_text('xfce')
            report.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                gate()
            report.write_bytes(b'report')
            manifest.write_bytes(manifest.read_bytes() + b' ')
            with self.assertRaises(subprocess.CalledProcessError):
                gate()
            release['images']['xfce']['tests']['resume']['sha256'] = '0'*64
            sign()
            with self.assertRaises(ValueError):
                gate()


class RC2UpdateTests(unittest.TestCase):
    """Signed RC2 fixtures, exercising real updater state and mocked system writes."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.key = Path(tmp.name) / 'private'
        cls.public = Path(tmp.name) / 'public'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-out', cls.key],
                       stderr=subprocess.PIPE, check=True)
        subprocess.run(['openssl', 'pkey', '-in', cls.key, '-pubout', '-out', cls.public], check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.old = self.root / 'old'
        self.new = self.root / 'new'
        self.boot_id = self.root / 'boot-id'
        self.boot_id.write_text('10000000-1111-2222-3333-444444444444\n')
        self.u = update.Update(self.root / 'config', self.root / 'state', self.root / 'system',
                               self.root / 'booted-system', boot_id=self.boot_id,
                               channel=update.CURRENT_CHANNEL)
        for directory in (self.old, self.new, self.u.state, self.u.managed.parent):
            directory.mkdir(parents=True)
        for generation, path in enumerate((self.old, self.new), 1):
            (self.root / f'system-{generation}-link').symlink_to(path)
        self.u.profile.symlink_to('system-1-link')
        self.u.booted.symlink_to(self.old)
        self.selected = self.old
        self.commands = []
        self.power = True
        self.real_subprocess = subprocess.run
        self.real_sync = update.os.sync
        p = patch.object(update.subprocess, 'run', side_effect=self.run_cmd)
        p.start()
        self.addCleanup(p.stop)
        p = patch.object(update.os, 'sync')
        p.start()
        self.addCleanup(p.stop)

        base = json.loads((Path(__file__).resolve().parents[1] / 'flake.lock').read_bytes())
        target = dict(base['nodes']['nixpkgs']['locked'])
        original_revision = 'd' * 40
        base['nodes']['nixpkgs']['locked']['rev'] = original_revision
        self.u.lock.write_text(json.dumps(base))
        self.old_lock = self.u.lock.read_bytes()
        self.u.managed.write_text('[]\n')
        self.u.state.joinpath('verified.json').write_bytes(b'legacy watermark')
        self.u.state.joinpath('update-sequence').write_text('999')
        self.u.state.joinpath('check.json').write_text('legacy status')
        self.release = dict(channel=update.CURRENT_CHANNEL, approved=True, commit='a'*40,
                            issuedAt=int(time.time()) - 10, expiresAt=int(time.time()) + 600,
                            sequence=2, previous=original_revision, nixpkgs=target,
                            managed=dict(packages=['jq'], previousSha256=update.sha(b'[]\n'),
                                         sha256=update.sha(b'["jq"]\n')), images={})
        for desktop in ('kde', 'xfce'):
            tests = update.BASE_TESTS + update.RC2_TESTS
            if desktop == 'kde':
                tests += update.RC2_KDE_TESTS
            digest = update.sha(desktop.encode())
            self.release['images'][desktop] = dict(sha256=digest, tests={
                test: dict(sha256=digest, evidence='e'*64, **{'pass': True}) for test in tests})
        self.cfg = dict(channel=update.CURRENT_CHANNEL, autoApply=True, minSequence=1,
                        url='https://example.invalid/rc2-channel',
                        keySha256=update.sha(self.public.read_bytes()))

    def select(self, generation):
        self.u.profile.unlink()
        self.u.profile.symlink_to(f'system-{generation}-link')

    def boot(self, target=None):
        self.u.booted.unlink()
        self.u.booted.symlink_to(target or self.selected)
        self.boot_id.write_text('20000000-1111-2222-3333-444444444444\n')

    def run_cmd(self, args, **kwargs):
        if args[0] == 'openssl':
            return self.real_subprocess(args, **kwargs)
        self.commands.append(args)
        if args == ['systemd-ac-power']:
            state = self.power.pop(0) if isinstance(self.power, list) else self.power
            return subprocess.CompletedProcess(args, 0 if state else 1)
        if args[:2] == ['nixos-rebuild', 'build']:
            (Path(kwargs['cwd']) / 'result').symlink_to(self.new)
        elif args[:2] == ['nixos-rebuild', 'boot']:
            self.select(2)
            self.selected = self.new
        elif args[0] == 'nix-env':
            self.assertEqual(args[-1], '1')
            self.select(1)
        elif args == [str(self.old) + '/bin/switch-to-configuration', 'boot']:
            self.selected = self.old
        else:
            raise AssertionError(f'Unexpected command: {args!r}')

    def signed(self):
        manifest = self.root / 'release.json'
        signature = self.root / 'release.sig'
        manifest.write_text(json.dumps(self.release))
        self.real_subprocess(['openssl', 'dgst', '-sha256', '-sign', self.key,
                              '-out', signature, manifest], check=True)
        return manifest.read_bytes(), signature.read_bytes()

    def receive(self, **config):
        with patch.object(update, 'download', return_value=self.signed()):
            self.u.update(self.public, self.cfg | config)
        return self.read_notice()

    def read_notice(self):
        notice = json.loads(self.u.notice.read_bytes())
        self.assertEqual(self.u.notice.stat().st_mode & 0o777, 0o644)
        self.assertTrue(set(notice) <= {'status', 'checkedAt', 'sequence',
                                         'rebootNeeded', 'rebootSequence', 'rebootTarget', 'bootId'})
        if self.boot_id.exists():
            self.assertEqual(notice['bootId'], self.boot_id.read_text().strip())
        else:
            self.assertNotIn('bootId', notice)
        self.assertIs(type(notice['checkedAt']), int)
        self.assertIs(type(notice['rebootNeeded']), bool)
        self.assertEqual('rebootSequence' in notice, notice['rebootNeeded'])
        self.assertEqual('rebootTarget' in notice, notice['rebootNeeded'])
        if notice['rebootNeeded']:
            self.assertEqual(notice['rebootTarget'], update.sha(os.fsencode(str(self.u.profile.resolve(strict=True)))))
            self.assertNotIn(str(self.u.profile.resolve(strict=True)), self.u.notice.read_text())
        self.assertNotIn('commit', notice)
        self.assertNotIn('reason', notice)
        return notice

    def assert_original(self):
        self.assertEqual(self.u.profile.resolve(), self.old)
        self.assertEqual(self.u.booted.resolve(), self.old)
        self.assertEqual(self.selected, self.old)
        self.assertEqual(self.u.lock.read_bytes(), self.old_lock)
        self.assertEqual(self.u.managed.read_text(), '[]\n')
        self.assertFalse(self.u.sequence.exists())
        self.assertFalse(self.u.prepared.exists())
        self.assertFalse(self.u.journal.exists())
        self.assertEqual(self.u.state.joinpath('verified.json').read_bytes(), b'legacy watermark')
        self.assertEqual(self.u.state.joinpath('update-sequence').read_text(), '999')
        self.assertEqual(self.u.state.joinpath('check.json').read_text(), 'legacy status')

    def test_exact_rc2_signed_gates_and_legacy_rejected(self):
        for desktop, case in [('kde', 'plasma-panel'), ('kde', 'dolphin-defaults'), ('kde', 'plasma-animations'),
                              ('xfce', 'chromium-theme'), ('xfce', 'external-backup'),
                              ('xfce', 'notification'), ('kde', 'auto-update')]:
            proof = self.release['images'][desktop]['tests'].pop(case)
            with self.assertRaises(ValueError):
                self.receive()
            self.assertEqual(self.read_notice()['status'], 'error')
            self.assertFalse(self.u.cache.exists())
            self.assertFalse(self.commands)
            self.release['images'][desktop]['tests'][case] = proof
        for seq in (0, True, 2**63):
            self.release['sequence'] = seq
            with self.assertRaises(ValueError):
                self.receive()
            self.assertFalse(self.u.cache.exists())
        self.release['sequence'] = 2
        self.release['channel'] = update.LEGACY_CHANNEL
        for approved in (True, False):
            self.release['approved'] = approved
            with self.assertRaises(ValueError):
                self.receive()
            self.assertFalse(self.u.cache.exists())
            self.assertFalse(self.commands)
        self.assert_original()

    def test_pending_and_disabled_updates_only_check(self):
        self.release['approved'] = False
        notice = self.receive()
        self.assertEqual(notice['status'], 'pending')
        self.assertFalse(notice['rebootNeeded'])
        self.assert_original()
        self.release.update(approved=True, sequence=3)
        notice = self.receive(autoApply=False)
        self.assertEqual(notice['status'], 'available')
        self.assertFalse(notice['rebootNeeded'])
        self.assert_original()
        self.assertFalse(self.commands)

    def test_network_offline_does_not_apply_cached_approval(self):
        self.receive(autoApply=False)
        cached = self.u.cache.read_bytes()
        with patch.object(update, 'download', side_effect=OSError('private URL and details')), \
                self.assertRaises(OSError):
            self.u.update(self.public, self.cfg)
        notice = self.read_notice()
        self.assertEqual(notice['status'], 'error')
        self.assertFalse(notice['rebootNeeded'])
        self.assertEqual(self.u.cache.read_bytes(), cached)
        self.assertNotIn('private URL', self.u.notice.read_text())
        self.assert_original()
        self.assertFalse(self.commands)

    def test_ac_required_before_build_and_during_activation(self):
        for state in (False, [True, False], [True, True, False], [True, True, True, False],
                      [True, True, True, True, False]):
            self.power = state
            self.commands.clear()
            notice = self.receive()
            self.assertEqual(notice['status'], 'available')
            self.assertFalse(notice['rebootNeeded'])
            self.assert_original()
            if state is False:
                self.assertEqual(self.commands, [['systemd-ac-power']])
        self.power = True
        notice = self.receive()
        self.assertTrue(notice['rebootNeeded'])
        self.assertEqual(notice['status'], 'prepared-for-boot')

    def test_automatic_signed_update_durable_reboot_no_stacking(self):
        notice = self.receive()
        self.assertEqual(notice['status'], 'prepared-for-boot')
        self.assertTrue(notice['rebootNeeded'])
        self.assertEqual(notice['rebootSequence'], 2)
        self.assertEqual(self.u.sequence.read_text(), '2')
        self.assertEqual(self.u.booted.resolve(), self.old)  # No reboot/live switch.
        self.assertEqual(self.u.profile.resolve(), self.new)
        self.assertEqual(self.u.managed.read_text(), '["jq"]\n')
        self.assertEqual(self.selected, self.new)
        self.assertFalse(self.u.journal.exists())
        self.assertNotIn('switch', [str(a) for cmd in self.commands for a in cmd])
        builds = [cmd for cmd in self.commands if cmd[:2] == ['nixos-rebuild', 'build']]
        self.assertEqual(len(builds), 1)
        self.assertEqual(self.receive()['status'], 'prepared-for-boot')
        self.assertEqual(len([c for c in self.commands if c[:2] == ['nixos-rebuild', 'build']]), 1)
        with patch.object(update, 'download', side_effect=OSError('offline')), self.assertRaises(OSError):
            self.u.update(self.public, self.cfg)
        notice = self.read_notice()
        self.assertEqual(notice['status'], 'error')
        self.assertTrue(notice['rebootNeeded'])
        self.assertEqual(notice['rebootSequence'], 2)
        self.release.update(sequence=3, approved=False)
        notice = self.receive()
        self.assertEqual(notice['status'], 'pending')
        self.assertTrue(notice['rebootNeeded'])
        self.assertEqual(notice['rebootSequence'], 2)
        self.release.update(sequence=4, approved=True, previous=self.release['nixpkgs']['rev'],
                            nixpkgs=dict(self.release['nixpkgs'], rev='b'*40),
                            managed=dict(self.release['managed'], previousSha256=update.sha(b'["jq"]\n')))
        latest = self.receive()
        self.assertEqual(latest['status'], 'available')
        self.assertEqual(latest['sequence'], 4)
        self.assertEqual(latest['rebootSequence'], 2)
        self.assertEqual(self.u.sequence.read_text(), '2')
        self.assertEqual(len([c for c in self.commands if c[:2] == ['nixos-rebuild', 'build']]), 1)
        # Reboot reconciliation is local-only, with identity cleared and last
        # network check timestamp retained even though a newer sequence exists.
        self.boot()
        self.u.refresh_notice()
        notice = self.read_notice()
        self.assertEqual(notice['status'], 'available')
        self.assertEqual(notice['checkedAt'], latest['checkedAt'])
        self.assertFalse(notice['rebootNeeded'])
        self.assertEqual(self.u.sequence.read_text(), '2')
        self.assertEqual(self.u.state.joinpath('update-sequence').read_text(), '999')

    def test_commit_interruption_recovers_reboot_identity(self):
        save = self.u.save
        def persist(data, phase):
            save(data, phase)
            if phase == 'committed':
                raise Cut()
        with patch.object(self.u, 'save', side_effect=persist), self.assertRaises(Cut):
            self.receive()
        self.assertTrue(self.u.journal.exists())
        self.assertFalse(self.u.sequence.exists())
        self.u.recover()
        self.assertFalse(self.u.journal.exists())
        self.assertEqual(self.u.sequence.read_text(), '2')
        self.assertEqual(self.u.profile.resolve(), self.new)
        self.u.refresh_notice()
        notice = self.read_notice()
        self.assertTrue(notice['rebootNeeded'])
        self.assertEqual(notice['rebootSequence'], 2)

    def test_commit_interruption_followed_by_grub_fallback_never_prompts(self):
        save = self.u.save
        def persist(data, phase):
            save(data, phase)
            if phase == 'committed':
                raise Cut()
        with patch.object(self.u, 'save', side_effect=persist), self.assertRaises(Cut):
            self.receive()
        self.boot(self.old)
        self.u.recover()
        self.u.refresh_notice()
        notice = self.read_notice()
        self.assertEqual(notice['status'], 'error')
        self.assertFalse(notice['rebootNeeded'])
        self.assertEqual(self.u.sequence.read_text(), '2')
        self.assertEqual(self.u.booted.resolve(), self.old)

    def test_identical_approval_is_current_without_staging(self):
        before = json.loads(self.old_lock)
        self.release.update(previous=before['nodes']['nixpkgs']['locked']['rev'],
                            nixpkgs=before['nodes']['nixpkgs']['locked'],
                            managed=dict(packages=[], previousSha256=update.sha(b'[]\n'),
                                         sha256=update.sha(b'[]\n')))
        self.assertEqual(self.receive()['status'], 'current')
        self.assertEqual(self.receive()['status'], 'current')
        self.assertFalse(self.read_notice()['rebootNeeded'])
        self.assertFalse(self.commands)
        self.assertFalse(self.u.prepared.exists())
        self.assertEqual(self.u.sequence.read_text(), '2')

    def test_applied_sequence_respects_manual_configuration_changes(self):
        self.receive()
        self.boot()
        self.u.managed.write_text('[]\n')
        with self.assertRaises(ValueError):
            self.receive()
        notice = self.read_notice()
        self.assertEqual(notice['status'], 'error')
        self.assertFalse(notice['rebootNeeded'])
        self.assertEqual(self.u.managed.read_text(), '[]\n')
        self.assertEqual(self.u.sequence.read_text(), '2')

    def test_grub_fallback_does_not_recommend_retry_or_stage_again(self):
        prepared = self.receive()
        self.assertTrue(prepared['rebootNeeded'])
        selected = self.u.profile.resolve()
        watermark = self.u.cache.read_bytes()
        self.boot(self.old)
        self.assertNotEqual(json.loads(self.u.notice.read_bytes())['bootId'],
                            self.boot_id.read_text().strip())
        self.u.refresh_notice()
        notice = self.read_notice()
        self.assertEqual(notice['status'], 'error')
        self.assertFalse(notice['rebootNeeded'])
        self.commands.clear()
        for seq in (2, 3):
            self.release['sequence'] = seq
            with patch.object(update, 'download') as network, self.assertRaises(ValueError):
                self.u.update(self.public, self.cfg)
            network.assert_not_called()
            self.assertEqual(self.read_notice()['status'], 'error')
            self.assertFalse(self.read_notice()['rebootNeeded'])
        self.assertEqual(self.u.sequence.read_text(), '2')
        self.assertEqual(self.u.cache.read_bytes(), watermark)
        self.assertEqual(self.u.profile.resolve(), selected)
        self.assertEqual(self.u.booted.resolve(), self.old)
        self.assertFalse(self.commands)

    def test_missing_boot_id_fails_closed_even_after_staging(self):
        self.boot_id.unlink()
        with patch.object(update, 'download') as network, self.assertRaises(ValueError):
            self.u.update(self.public, self.cfg)
        network.assert_not_called()
        self.assertEqual(self.read_notice()['status'], 'error')
        self.assertFalse(self.read_notice()['rebootNeeded'])
        self.assert_original()
        self.boot_id.write_text('10000000-1111-2222-3333-444444444444\n')
        self.receive()
        self.boot_id.unlink()
        self.u.refresh_notice()
        self.assertEqual(self.read_notice()['status'], 'error')
        self.assertFalse(self.read_notice()['rebootNeeded'])
        self.assertEqual(self.u.sequence.read_text(), '2')

    def test_boot_refresh_clears_prepared_notice(self):
        self.receive()
        self.boot()
        with patch.object(update, 'download') as network:
            self.u.refresh_notice()
            network.assert_not_called()
        notice = self.read_notice()
        self.assertEqual(notice['status'], 'applied')
        self.assertFalse(notice['rebootNeeded'])
        self.assertEqual(self.receive()['status'], 'applied')

    def test_legacy_journal_cannot_be_abandoned_or_reinterpreted(self):
        old_journal = b'{"phase":"prepared","sequence":99}'
        self.u.journal.write_bytes(old_journal)
        with patch.object(update, 'download') as network:
            with self.assertRaises(ValueError):
                self.u.update(self.public, self.cfg)
            network.assert_not_called()
        self.assertEqual(self.u.journal.read_bytes(), old_journal)
        self.assertFalse(self.u.cache.exists())
        self.assertFalse(self.u.sequence.exists())
        self.assertEqual(self.read_notice()['status'], 'error')

    def test_unavailable_boot_identity_cannot_stage(self):
        self.u.booted.unlink()
        with self.assertRaises(ValueError):
            self.receive()
        self.assertEqual(self.read_notice()['status'], 'error')
        self.assertFalse(self.commands)
        self.assertFalse(self.u.sequence.exists())
        self.u.booted.symlink_to(self.old)
        self.assert_original()

    def test_reboot_target_is_exact_and_disappears_after_manual_profile_change(self):
        notice = self.receive()
        self.assertTrue(notice['rebootNeeded'])
        self.assertEqual(notice['rebootTarget'], update.sha(os.fsencode(str(self.new.resolve()))))
        manual = self.root / 'manual-next-boot'
        manual.mkdir()
        (self.root / 'system-3-link').symlink_to(manual)
        self.select(3)
        stale = json.loads(self.u.notice.read_bytes())
        self.assertNotEqual(stale['rebootTarget'], update.sha(os.fsencode(str(self.u.profile.resolve()))))
        self.u.refresh_notice()
        current = self.read_notice()
        self.assertFalse(current['rebootNeeded'])
        self.assertNotIn('rebootTarget', current)
        self.assertEqual(current['status'], 'error')
        self.assertEqual(self.u.profile.resolve(), manual)

    def test_external_next_boot_selection_cannot_be_superseded(self):
        self.select(2)
        notice = self.receive()
        self.assertEqual(notice['status'], 'available')
        self.assertFalse(notice['rebootNeeded'])
        self.assertEqual(self.u.profile.resolve(), self.new)
        self.assertFalse(self.commands)
        self.assertFalse(self.u.sequence.exists())

    def test_channel_pinned_locally(self):
        with patch.object(update, 'download') as network, self.assertRaises(ValueError):
            self.u.update(self.public, self.cfg | {'channel': update.LEGACY_CHANNEL})
        network.assert_not_called()
        self.assert_original()

    def test_rc2_replay_and_reused_sequence_fail_closed(self):
        self.receive(autoApply=False)
        cached = self.u.cache.read_bytes()
        for seq in (1, 2):
            self.release.update(sequence=seq, approved=False)
            with self.assertRaises(ValueError):
                self.receive()
            self.assertEqual(self.u.cache.read_bytes(), cached)
        self.assert_original()

    def test_new_channel_config_and_gates_remain_local(self):
        conf = json.loads((Path(__file__).resolve().parents[1] / 'config/testing-channel.json').read_bytes())
        self.assertEqual(conf['channel'], update.CURRENT_CHANNEL)
        self.assertTrue(conf['autoApply'])
        self.assertTrue(conf['url'].endswith('/rc2-channel'))
        self.assertEqual(update.sha(conf['publicKey'].encode()), conf['keySha256'])


if __name__ == '__main__':
    unittest.main()
