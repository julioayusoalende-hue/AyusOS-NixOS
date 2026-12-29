import json
import hashlib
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


if __name__ == '__main__':
    unittest.main()
