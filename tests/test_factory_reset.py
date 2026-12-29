"""Pure planning tests: never create, delete or mount real subvolumes."""
from pathlib import Path
import importlib.util
import json
import tempfile
import unittest
import subprocess
import sys
import shutil
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('factory_reset', ROOT / 'scripts/factory_reset.py')
factory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(factory)


class FactoryResetTests(unittest.TestCase):
    def setUp(self):
        self.devices = mock.patch.object(factory, 'validate_devices', return_value=('/dev/test2', '/dev/test1'))
        self.check_devices = self.devices.start()
        self.addCleanup(self.devices.stop)
        ids = mock.patch.object(factory, 'subvolume_id', side_effect=lambda path: path.stat().st_ino)
        ids.start()
        self.addCleanup(ids.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.top = Path(self.temp.name) / "volume"
        self.top.mkdir()
        point = self.top / '@factory'
        for name in ['root', 'home']:
            (point / name).mkdir(parents=True)
        self.record = {'version': 1, 'filesystem_uuid': '12345678-1234-1234-1234-123456789abc',
                       'system': '/nix/store/' + 'a' * 32 + '-nixos-system-ayusos-test'}
        (point / 'manifest.json').write_text(json.dumps(self.record))

    def test_interruption_after_exchange_keeps_both_trees(self):
        exchange = factory.exchange_subvolumes
        def interrupt(active, staged):
            exchange(active, staged)
            raise InterruptedError()
        with mock.patch.object(factory, 'exchange_subvolumes', side_effect=interrupt):
            with self.assertRaises(InterruptedError):
                self.exercise_restore('erase-all')
        self.assertTrue((self.top / '@').is_dir())
        self.assertTrue((self.top / '@ayusos-reset-root').is_dir())
        self.assertEqual((self.top / '@home/documento.txt').read_text(), 'Documento personal')
        record = json.loads((self.top / '@factory/transaction.json').read_text())
        self.assertEqual(record['stage'], 'exchanging-root')

    def test_offline_store_links(self):
        store = self.top / '@nix/store'
        for name in ['system', 'profile/bin', 'nix/bin']:
            (store / name).mkdir(parents=True)
        (store / 'system/sw').symlink_to('/nix/store/profile')
        tool = store / 'profile/bin/nix-env'
        tool.symlink_to('/nix/store/nix/bin/nix-env')
        path = 'system/sw/bin/nix-env'
        self.assertFalse(factory.store_file_exists(store, path))
        (store / 'nix/bin/nix').touch()
        (store / 'nix/bin/nix-env').symlink_to('nix')
        self.assertTrue(factory.store_file_exists(store, path))
        for bad in ['/etc/passwd', '../../../outside', 'nix-env']:
            tool.unlink()
            tool.symlink_to(bad)
            self.assertFalse(factory.store_file_exists(store, path))

    def test_both_modes_share_the_original_generation(self):
        for mode in ['keep-documents', 'erase-all']:
            review = factory.plan(self.top, mode)
            self.assertEqual(review['system'], self.record['system'])
            self.assertIn('warning', review)
        self.assertNotEqual(factory.plan(self.top, 'keep-documents')['preserve'],
                            factory.plan(self.top, 'erase-all')['preserve'])

    def test_reject_unknown_mode_and_live_root(self):
        for root, mode in [(self.top, 'erase-disk'), ('/', 'erase-all')]:
            with self.assertRaises(ValueError):
                factory.plan(root, mode)

    def test_no_execution_without_confirmation(self):
        proc = subprocess.run([sys.executable, str(ROOT / 'scripts/factory_reset.py'),
                               'restore', '--root', str(self.top), '--mode', 'erase-all'], capture_output=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue((self.top / '@factory/manifest.json').is_file())
        self.assertFalse((self.top / '@factory/transaction.json').exists())

    def exercise_restore(self, mode, cut=None):
        self.prepare()
        self.simulate(mode, cut)

    def prepare(self):
        for name in ['@', '@home', '@nix', '@log', '@cache']:
            (self.top / name).mkdir()
        for name in ['bin/switch-to-configuration', 'sw/bin/nix-env']:
            path = self.top / '@nix/store' / Path(self.record['system']).name / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        (self.top / '@home/documento.txt').write_text('Documento personal')
        (self.top / '@home/.correo').write_text('Correo personal')
        (self.top / '@factory/home/initial.txt').write_text('Estado original')
        manifest = self.record | {'boot_uuid': 'ABCD-1234'}
        (self.top / '@factory/manifest.json').write_text(json.dumps(manifest))

    def simulate(self, mode, cut=None, cleanup=False):
        manifest = self.record
        commands = []
        def fake_run(*args, **kwargs):
            commands.append(tuple(map(str, args)))
            if args[:3] == ('btrfs', 'subvolume', 'snapshot'):
                shutil.copytree(args[3], args[4])
            elif args[:3] == ('btrfs', 'subvolume', 'create'):
                Path(args[3]).mkdir()
            elif args[:3] == ('btrfs', 'subvolume', 'delete'):
                shutil.rmtree(args[3])
            if cut == args[0] or (cut == 'purge' and args[:3] == ('btrfs', 'subvolume', 'delete')):
                raise InterruptedError()
            elif args[0] == 'umount' and str(args[1]).split('/')[-1].startswith('ayusos-restored-'):
                for child in Path(args[1]).iterdir():
                    shutil.rmtree(child) if child.is_dir() else child.unlink()
        def fake_output(*args):
            if args[0] == 'findmnt':
                return json.dumps({'filesystems': [{'uuid': manifest['filesystem_uuid'], 'target': str(self.top)}]})
            return ''
        with mock.patch.object(factory, 'run', side_effect=fake_run), mock.patch.object(factory, 'output', side_effect=fake_output):
            factory.restore_offline(self.top, mode)
        self.assertEqual(any(c[0] == 'nixos-enter' for c in commands), not cleanup)
        self.assertFalse((self.top / '@factory/transaction.json').exists())

    def test_second_user_preserved_without_account(self):
        self.prepare()
        (self.top / '@/etc').mkdir()
        (self.top / '@/etc/passwd').write_text('extra:x:1101:100:Extra:/home/extra:/bin/sh')
        home = self.top / '@home/extra'
        home.mkdir()
        doc = home / 'personal'
        doc.write_text('archivo de prueba')
        original = doc.stat()
        self.simulate('keep-documents')
        self.assertFalse((self.top / '@/etc/passwd').exists())
        self.assertEqual(doc.read_text(), 'archivo de prueba')
        self.assertEqual((doc.stat().st_uid, doc.stat().st_ino), (original.st_uid, original.st_ino))

    def test_foreign_esp_fails_before_any_change(self):
        self.prepare()
        secondary = self.top / 'other-disk'
        secondary.write_bytes(b'EFI')
        self.check_devices.side_effect = ValueError('ESP ajena')
        with self.assertRaises(ValueError):
            self.simulate('erase-all')
        self.assertFalse((self.top / '@factory/transaction.json').exists())
        self.assertEqual(secondary.read_bytes(), b'EFI')
        self.assertEqual((self.top / '@home/documento.txt').read_text(), 'Documento personal')

    def test_readonly_probe_never_replays_log(self):
        import stat
        with mock.patch.object(factory.os, 'stat', return_value=mock.Mock(st_mode=stat.S_IFBLK)), \
                mock.patch.object(factory, 'output', side_effect=['example', '']), \
                mock.patch.object(factory.tempfile, 'TemporaryDirectory') as tmp, \
                mock.patch.object(factory, 'run') as command:
            tmp.return_value.__enter__.return_value = '/run/example'
            with factory.device_mount('/dev/example'):
                pass
            command.assert_any_call('mount', '-t', 'btrfs', '-o', 'subvolid=5,ro,rescue=nologreplay',
                                    '/dev/example', '/run/example')

    def test_partition_ancestry(self):
        disk = dict(path='/dev/vda', type='disk')
        esp = dict(path='/dev/vda1', type='part', pkname='/dev/vda', uuid='ABCD-1234',
                   fstype='vfat', parttype=factory.ESP_GUID, mountpoints=[None])
        root = dict(path='/dev/vda2', type='part', uuid='root', fstype='btrfs', pkname='/dev/vda')
        def check(rows):
            return factory.partition_pair(rows, 'root', 'ABCD-1234')
        self.assertEqual(check([disk, esp, root]), ('/dev/vda2', '/dev/vda1'))
        luks = dict(root, uuid='outer', fstype='crypto_LUKS', fsver='2')
        mapper = dict(root, path='/dev/mapper/test', type='crypt', pkname='/dev/vda2')
        self.assertEqual(check([disk, esp, luks, mapper]), ('/dev/mapper/test', '/dev/vda1'))
        for invalid in [dict(esp, pkname='/dev/vdb'), dict(esp, mountpoints=['/boot']),
                        dict(esp, fstype='ext4'), dict(esp, parttype='other')]:
            with self.assertRaises(ValueError):
                check([disk, invalid, luks, mapper])
        with self.assertRaises(ValueError):
            check([disk, esp, root, dict(esp, path='/dev/vdb1')])

    def test_resume_after_exchange_and_reject_wrong_mode(self):
        exchange = factory.exchange_subvolumes
        def interrupt(active, staged):
            exchange(active, staged)
            raise InterruptedError()
        with mock.patch.object(factory, 'exchange_subvolumes', side_effect=interrupt):
            with self.assertRaises(InterruptedError):
                self.exercise_restore('erase-all')
        inode = (self.top / '@').stat().st_ino
        with self.assertRaises(ValueError):
            self.simulate('keep-documents')
        self.simulate('erase-all')
        self.assertEqual((self.top / '@').stat().st_ino, inode)
        self.assertTrue((self.top / '@home/initial.txt').exists())

    def test_resume_while_preparing(self):
        with self.assertRaises(InterruptedError):
            self.exercise_restore('keep-documents', 'btrfs')
        self.simulate('keep-documents')
        self.assertTrue((self.top / '@home/.correo').exists())

    def test_resume_bootloader(self):
        with self.assertRaises(InterruptedError):
            self.exercise_restore('keep-documents', 'nixos-enter')
        self.simulate('keep-documents')

    def test_resume_cleanup(self):
        with self.assertRaises(InterruptedError):
            self.exercise_restore('erase-all', 'purge')
        self.simulate('erase-all', cleanup=True)
        self.assertFalse(list(self.top.glob('@ayusos-*')))

    def test_refuse_legacy_journal(self):
        self.prepare()
        (self.top / '@factory/transaction.json').write_text('{"stage":"preparing"}')
        with self.assertRaises(ValueError):
            self.simulate('erase-all')

    def test_reject_replaced_target(self):
        with self.assertRaises(InterruptedError):
            self.exercise_restore('erase-all', 'nixos-enter')
        (self.top / '@home').rename(self.top / 'unrelated')
        (self.top / '@home').mkdir()
        with self.assertRaises(ValueError):
            self.simulate('erase-all')

    def test_keep_mode_preserves_documents_and_hidden_personal_data(self):
        self.exercise_restore('keep-documents')
        self.assertEqual((self.top / '@home/documento.txt').read_text(), 'Documento personal')
        self.assertEqual((self.top / '@home/.correo').read_text(), 'Correo personal')
        self.assertTrue((self.top / '@factory/home/initial.txt').exists())

    def test_erase_mode_returns_home_to_initial_contents(self):
        self.exercise_restore('erase-all')
        self.assertTrue((self.top / '@home/initial.txt').exists())
        self.assertFalse((self.top / '@home/documento.txt').exists())
        self.assertFalse((self.top / '@home/.correo').exists())

    def test_gc_root_follows_only_profile_links(self):
        profile = self.top / 'system'
        (self.top / 'system-1-link').symlink_to(self.record['system'])
        profile.symlink_to('system-1-link')
        self.assertEqual(factory.system_link(profile), self.record['system'])
        profile.unlink()
        profile.symlink_to('/etc/shadow')
        with self.assertRaises(ValueError):
            factory.system_link(profile)


if __name__ == '__main__':
    unittest.main()
