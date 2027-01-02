"""External backup guard tests; real Restic round trip uses dummy files only."""
import contextlib
import json
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import backup

_guide_spec = importlib.util.spec_from_file_location("backup_guide", ROOT / "scripts/backup-guide.py")
backup_guide = importlib.util.module_from_spec(_guide_spec)
_guide_spec.loader.exec_module(backup_guide)


class BackupSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.config = {'repository': '/mnt/copy/AyusOS', 'mountPoint': '/mnt/copy',
                       'filesystemUUID': 'abcd-1234', 'initialize': True,
                       'pruneManaged': True, 'passwordFile': '/var/lib/ayusos/secrets/restic-password',
                       'environmentFile': None}
        self.mount = {'target': '/mnt/copy', 'uuid': 'abcd-1234', 'fstype': 'ext4',
                      'fsroot': '/', 'options': 'rw,nosuid', 'id': 42}
        self.internal = [{'uuid': '1234-abcd', 'id': 3}]

    def test_missing_mount_does_not_create_any_directory(self):
        with mock.patch.object(backup, 'mount_info', side_effect=backup.BackupError('not mounted')), \
                mock.patch.object(backup, 'open_trusted_directory') as open_dir, mock.patch.object(os, 'mkdir') as mkdir:
            with self.assertRaises(backup.BackupError):
                with backup.local_repository(self.config):
                    self.fail('accepted missing mount')
            open_dir.assert_not_called()
            mkdir.assert_not_called()

    def test_root_relative_and_user_mount_rejected(self):
        for repo, mount in (('/AyusOS', '/'), ('/mnt/AyusOS', '/mnt'),
                            ('/home/user/backup', '/home/user'), ('/mnt/copias/../data', '/mnt/copias'),
                            ('/mnt/copias/nested/AyusOS', '/mnt/copias'), ('backup', '/mnt/copias')):
            with self.subTest(repo=repo):
                with self.assertRaises(backup.BackupError):
                    backup.validate_local_config(repo, mount, 'abcd-1234')
        self.assertEqual(backup.validate_local_config(**{
            'repository': self.config['repository'], 'mount_point': self.config['mountPoint'],
            'uuid': self.config['filesystemUUID']}), (Path('/mnt/copy/AyusOS'), Path('/mnt/copy')))

    def test_wrong_null_ro_same_fs_bind_and_nonposix_uuid_rejected(self):
        for changes in ({'uuid': 'different'}, {'uuid': None}, {'target': '/mnt/other'},
                        {'fsroot': '/other-folder'}, {'fstype': 'vfat'}, {'options': 'ro,nosuid'}, {'id': None}):
            with self.subTest(changes=changes):
                with self.assertRaises(backup.BackupError):
                    backup.validate_mount_entry(self.mount | changes, Path('/mnt/copy'), 'abcd-1234', self.internal)
        with self.assertRaises(backup.BackupError):
            backup.validate_mount_entry(self.mount, Path('/mnt/copy'), 'abcd-1234', [{'uuid': 'abcd-1234', 'id': 7}])
        self.assertEqual(backup.validate_mount_entry(self.mount, Path('/mnt/copy'), 'abcd-1234', self.internal), 42)

    def test_late_mount_change_rejected_before_creation(self):
        fd = os.open(self.directory, os.O_DIRECTORY)
        with mock.patch.object(backup, 'mount_info', side_effect=[self.mount, *self.internal * 3]), \
             mock.patch.object(backup, 'open_trusted_directory', return_value=fd), \
             mock.patch.object(backup, 'mount_id', return_value=99), mock.patch.object(os, 'mkdir') as mkdir:
            with self.assertRaises(backup.BackupError):
                with backup.local_repository(self.config):
                    self.fail('accepted switched mount')
            mkdir.assert_not_called()

    def test_secret_permissions_and_symlinks(self):
        p = self.directory / 'password'
        p.write_text('a test-only long password\n')
        for mode, allowed in ((0o600, True), (0o400, True), (0o644, False), (0o660, False)):
            p.chmod(mode)
            if allowed:
                backup.secure_secret_info(p.stat(), uid=os.geteuid())
            else:
                with self.assertRaises(backup.BackupError):
                    backup.secure_secret_info(p.stat(), uid=os.geteuid())
        link = self.directory / 'symlink'
        link.symlink_to(p)
        with self.assertRaises(OSError):
            os.open(link, backup.REGULAR)
        with self.assertRaises(backup.BackupError):
            backup.open_secret('/nix/store/secret')
        with self.assertRaises(backup.BackupError):
            backup.open_secret('/home/user/secret')

    def test_existing_unrelated_or_linked_repository_refused(self):
        repo = self.directory / 'repo'
        repo.mkdir(0o700)
        fd = os.open(repo, os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        self.assertTrue(backup.check_repo_tree(fd, uid=os.geteuid()))
        unrelated = repo / 'holiday-photo'
        unrelated.write_bytes(b'preserve')
        with self.assertRaises(backup.BackupError):
            backup.check_repo_tree(fd, uid=os.geteuid())
        self.assertEqual(unrelated.read_bytes(), b'preserve')
        unrelated.unlink()
        (repo / 'config').write_text('test')
        (repo / 'data').symlink_to(self.directory)
        with self.assertRaises(backup.BackupError):
            backup.check_repo_tree(fd, uid=os.geteuid())

    def test_repository_scan_rejects_missing_root_and_traversal_error(self):
        repo = self.directory / 'repo'
        repo.mkdir(0o700)
        fd = os.open(repo, backup.DIRECTORIES)
        self.addCleanup(os.close, fd)
        with mock.patch.object(os, 'fwalk', return_value=iter(())):
            with self.assertRaises(backup.BackupError):
                backup.check_repo_tree(fd, uid=os.geteuid())

        def error(*args, **kwargs):
            kwargs['onerror'](PermissionError('unreadable test subtree'))

        with mock.patch.object(os, 'fwalk', side_effect=error):
            with self.assertRaises(backup.BackupError):
                backup.check_repo_tree(fd, uid=os.geteuid())
        self.assertTrue(backup.check_repo_tree(fd, uid=os.geteuid()))

    def test_repository_scan_independent_of_previous_cursor_and_path(self):
        repo = self.directory / 'repo'
        repo.mkdir(0o700)
        fd = os.open(repo, backup.DIRECTORIES)
        self.addCleanup(os.close, fd)
        # Exercise previous enumeration plus a pathname replacement:
        # only the original pinned directory may be inspected.
        self.assertEqual(os.listdir(fd), [])
        self.assertEqual(len(list(os.fwalk('.', dir_fd=fd))), 1)
        original = self.directory / 'original'
        repo.rename(original)
        repo.mkdir(0o700)
        (original / 'unrelated').write_text('must be preserved')
        with self.assertRaises(backup.BackupError):
            backup.check_repo_tree(fd, uid=os.geteuid())
        self.assertEqual((original / 'unrelated').read_text(), 'must be preserved')
        self.assertEqual(list(repo.iterdir()), [])
        (original / 'unrelated').unlink()
        (original / 'config').write_text('test configuration')
        self.assertFalse(backup.check_repo_tree(fd, uid=os.geteuid()))
        self.assertFalse(backup.check_repo_tree(fd, uid=os.geteuid()))

    def test_remote_env_has_no_execution_or_local_path_escape(self):
        self.assertEqual(backup.parse_environment(b'AWS_ACCESS_KEY_ID="test value"\n'), {'AWS_ACCESS_KEY_ID': 'test value'})
        for raw in (b'PATH=/evil\n', b'LD_PRELOAD=/evil\n', b'RESTIC_PASSWORD_COMMAND=evil\n',
                    b'AWS_ACCESS_KEY_ID=x\nAWS_ACCESS_KEY_ID=y\n'):
            with self.assertRaises(backup.BackupError):
                backup.parse_environment(raw)
        for repo in ('local:/etc', './relative', 'rest:https://user:password@host/backup', 'sftp://user:password@host/backup',
                     'rest:https://host/path?token=dummy', 's3:https://host/path#dummy',
                     'rest:https://token@host/backup', 'rest:https://user%3Apassword@host/backup',
                     'sftp:user:password@host:/backup', 'sftp:user@host:/backup?token=dummy',
                     'sftp://user@host/path', 'rclone:remote:path?token=dummy',
                     'rest:http://host/backup', 's3:http://host/bucket', 's3:HTTP://host/bucket',
                     'rest:host/path', 'unknown:foo'):
            with self.assertRaises(backup.BackupError):
                backup.remote_uri(repo)
        self.assertEqual(backup.remote_uri('sftp:user@host:/backups/ayusos'), 'sftp:user@host:/backups/ayusos')
        self.assertEqual(backup.remote_uri('rest:https://host/backup'), 'rest:https://host/backup')
        self.assertEqual(backup.remote_uri('s3:host/bucket/path'), 's3:host/bucket/path')

    def test_remote_transport_rejects_plaintext_and_unapproved_endpoint_override(self):
        for auth_url in ('http://host/v3', 'https://token@host/v3', 'https://host/v3?token=dummy'):
            with self.assertRaises(backup.BackupError):
                backup.parse_environment(('OS_AUTH_URL=' + auth_url + '\n').encode())
        self.assertEqual(backup.parse_environment(b'OS_AUTH_URL=https://host/v3\n'), {'OS_AUTH_URL': 'https://host/v3'})
        for settings in (b'endpoint = http://host', b'no_check_certificate = true',
                         b'{"token_uri":"http:\\/\\/host"}'):
            with self.assertRaises(backup.BackupError):
                backup.check_auxiliary_transport(settings)
        backup.check_auxiliary_transport(b'endpoint = https://host')
        with mock.patch.dict(os.environ, {'AWS_ENDPOINT_URL': 'http://host',
                                         'OS_STORAGE_URL': 'http://host',
                                         'ST_AUTH': 'http://host',
                                         'AZURE_ENDPOINT_SUFFIX': 'host',
                                         'RCLONE_NO_CHECK_CERTIFICATE': 'true',
                                         'RESTIC_AWS_ASSUME_ROLE_STS_ENDPOINT': 'http://host'}), \
             mock.patch.object(subprocess, 'run') as command:
            backup.run_restic('s3:host/bucket', 7, None, ['check'], {'AWS_ACCESS_KEY_ID': 'dummy'})
            env = command.call_args.kwargs['env']
            self.assertEqual(env.get('AWS_ACCESS_KEY_ID'), 'dummy')
            for key in ('AWS_ENDPOINT_URL', 'OS_STORAGE_URL', 'ST_AUTH', 'AZURE_ENDPOINT_SUFFIX',
                        'RCLONE_NO_CHECK_CERTIFICATE', 'RESTIC_AWS_ASSUME_ROLE_STS_ENDPOINT'):
                self.assertNotIn(key, env)

    def test_cancellation_has_no_secret_or_destination_changes(self):
        p = self.directory / 'password'
        parent_fd = os.open(self.directory, os.O_DIRECTORY)
        with mock.patch.object(backup, 'PASSWORD', p), mock.patch.object(os, 'geteuid', return_value=0), \
             mock.patch.object(backup, 'open_trusted_directory', return_value=parent_fd), \
             mock.patch.object(backup.getpass, 'getpass', side_effect=KeyboardInterrupt):
            self.assertEqual(1, backup.create_password())
        self.assertFalse(p.exists())

    def test_maintenance_lock_contention_and_unsafe_link(self):
        parent = os.open(self.directory, os.O_DIRECTORY)
        self.addCleanup(os.close, parent)
        first = backup.open_lock(parent, 'maintenance.lock', owner=os.geteuid())
        second = backup.open_lock(parent, 'maintenance.lock', owner=os.geteuid())
        self.addCleanup(os.close, second)
        try:
            backup.acquire_lock(first, 'busy')
            with self.assertRaises(backup.BackupError):
                backup.acquire_lock(second, 'busy', timeout=0)
        finally:
            os.close(first)
        backup.acquire_lock(second, 'busy', timeout=0)
        link = self.directory / 'unsafe.lock'
        link.symlink_to(self.directory / 'maintenance.lock')
        with self.assertRaises(OSError):
            backup.open_lock(parent, 'unsafe.lock', owner=os.geteuid())

    def test_partial_backup_does_not_prune_and_retention_only_uses_managed_tag(self):
        with mock.patch.object(backup, 'run_restic') as restic:
            restic.side_effect = [subprocess.CompletedProcess([], 0), subprocess.CompletedProcess([], 3)]
            with self.assertRaises(backup.BackupError):
                backup.backup_to('test', 3, 4, False, self.config, 'managed')
            self.assertEqual(len(restic.call_args_list), 2)
        with mock.patch.object(backup, 'run_restic', return_value=subprocess.CompletedProcess([], 0)) as restic:
            backup.backup_to('test', 3, 4, False, self.config, 'managed')
            self.assertEqual(restic.call_args_list[-1].args[3], ['forget', '--tag', 'managed',
                '--keep-daily', '7', '--keep-weekly', '4', '--keep-monthly', '6', '--prune'])

    def test_guide_lists_only_nonsystem_supported_disks(self):
        def volume(name, fs, uuid, points):
            return {'name': name, 'path': '/dev/' + name, 'size': 32 * 1024**3,
                    'fstype': fs, 'uuid': uuid, 'mountpoints': points}
        system = {'name': 'vda', 'model': 'System disk', 'children': [
            volume('vda1', 'ext4', 'aaaa-1111', ['/']),
            volume('vda2', 'ext4', 'aaaa-2222', ['/mnt/system-side'])]}
        separate = {'name': 'vdb', 'model': 'USB Backup', 'children': [
            volume('vdb1', 'ext4', 'bbbb-1111', ['/mnt/copias']),
            volume('vdb2', 'xfs', 'bbbb-2222', [None]),
            volume('vdb3', 'vfat', 'bbbb-3333', [None])]}
        desktop = {'name': 'vdc', 'model': 'External', 'children': [
            volume('vdc1', 'btrfs', 'cccc-1111', ['/run/media/user/data'])]}
        clone1 = {'name': 'vdd', 'children': [volume('vdd1', 'ext4', 'dddd-1111', [None])]}
        clone2 = {'name': 'vde', 'children': [volume('vde1', 'ext4', 'dddd-1111', [None])]}
        rows = backup_guide.candidate_rows({'blockdevices': [system, separate, desktop, clone1, clone2]})
        self.assertEqual([row[0] for row in rows], ['/dev/vdb1', '/dev/vdb2', '/dev/vdc1'])
        self.assertEqual(rows[0][1:6], ('USB Backup', '32.0 GiB', 'ext4', 'bbbb-1111', '/mnt/copias'))
        self.assertIn('Montado bajo /mnt', rows[0][6])
        self.assertIn('Sin montar', rows[1][6])
        self.assertIn('Montaje no admitido', rows[2][6])
        with self.assertRaises(ValueError):
            backup_guide.candidate_rows({'blockdevices': [separate, desktop]})

    def test_real_encrypted_backup_and_restoration_pinned_directory(self):
        binary = os.environ.get('AYUSOS_RESTIC') or shutil.which('restic')
        if not binary:
            if os.environ.get('AYUSOS_REQUIRE_NATIVE_RESTIC'):
                self.fail('native Restic unavailable')
            self.skipTest('Restic not installed; run with AYUSOS_RESTIC')
        source = self.directory / 'source'
        source.mkdir(0o700)
        data = b'Only a dummy document for the backup integration test\n'
        document = source / 'document.txt'
        document.write_bytes(data)
        repo = self.directory / 'repo'
        repo.mkdir(0o700)
        password = self.directory / 'pass'
        password.write_text('test-only random-like password\n')
        password.chmod(0o600)
        password_fd = os.open(password, backup.REGULAR)
        repo_fd = os.open(repo, backup.DIRECTORIES)
        self.addCleanup(os.close, repo_fd)
        self.addCleanup(os.close, password_fd)
        # Switch the original pathname after obtaining its descriptor. The
        # backend must keep using the opened repository and not this replacement.
        original = self.directory / 'original'
        repo.rename(original)
        repo.mkdir(0o700)
        repo_arg = f'local:/proc/self/fd/{repo_fd}'
        tag = 'ayusos-managed-' + '0' * 32
        config = self.config | {'pruneManaged': False}
        backup.backup_to(repo_arg, password_fd, repo_fd, True, config, tag,
                         sources=(str(source),), binary=binary)
        self.assertEqual(list(repo.iterdir()), [])
        self.assertTrue((original / 'config').is_file())
        self.assertFalse(backup.check_repo_tree(repo_fd, uid=os.geteuid()))
        def restic(args, capture=False):
            return backup.checked(backup.run_restic(repo_arg, password_fd, repo_fd, args,
                binary=binary, capture=capture), 'integration')
        restic(['backup', '--tag', 'manual', str(source)])
        backup.backup_to(repo_arg, password_fd, repo_fd, False, self.config, tag,
                         sources=(str(source),), binary=binary)
        snapshots = json.loads(restic(['snapshots', '--json'], capture=True).stdout)
        self.assertTrue(any('manual' in s.get('tags', []) for s in snapshots))
        target = self.directory / 'restore'
        target.mkdir(0o700)
        restic(['restore', 'latest', '--tag', tag, '--target', str(target), '--verify'])
        recovered = target / str(document).lstrip('/')
        self.assertEqual(recovered.read_bytes(), data)
        self.assertEqual(list(repo.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
