"""Notification transitions and malformed/untrusted public backup status."""
from pathlib import Path
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import backup_notice as notice


class BackupNoticeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.cfg = self.base / 'config.json'
        self.status = self.base / 'status.json'
        self.seen = self.base / 'seen.json'
        self.owner = os.getuid()
        self.identifier = 'a' * 64
        self.notify = mock.Mock(return_value=True)
        self.write_config()

    def write_config(self, enabled=True, ident=None):
        self.cfg.write_text(json.dumps({'enabled': enabled, 'configurationId': ident or self.identifier}))
        self.cfg.chmod(0o644)

    def write_status(self, state, ident=None, message='No se debe mostrar este diagnóstico'):
        self.status.write_text(json.dumps({'configurationId': ident or self.identifier, 'state': state,
            'message': message, 'lastAttempt': '2026-12-30T00:00:00Z', 'lastSuccess': '2026-12-30T00:00:00Z' if state == 'ok' else None}))
        self.status.chmod(0o644)

    def poll(self):
        return notice.poll_backup_notice(self.notify, self.cfg, self.status, self.seen, owner=self.owner)

    def test_error_once_success_after_error_once(self):
        self.write_status('running')
        self.assertFalse(self.poll())
        self.write_status('error')
        self.assertTrue(self.poll())
        self.assertFalse(self.poll())
        self.write_status('running')
        self.assertFalse(self.poll())
        self.write_status('error')
        self.assertFalse(self.poll())
        self.write_status('ok')
        self.assertTrue(self.poll())
        self.assertFalse(self.poll())
        self.assertEqual(self.notify.call_count, 2)
        self.assertIn('incompleta', self.notify.call_args_list[0].args[0])
        self.assertIn('recuperada', self.notify.call_args_list[1].args[0])
        self.assertNotIn('diagnóstico', str(self.notify.call_args_list))

    def test_first_success_and_stale_configuration(self):
        self.write_status('ok', ident='b' * 64)
        self.assertFalse(self.poll())
        self.write_status('ok')
        self.assertTrue(self.poll())
        self.assertIn('Primera', self.notify.call_args.args[0])
        self.write_config(enabled=False)
        self.assertFalse(self.poll())
        self.assertFalse(self.seen.exists())

    def test_invalid_mode_symlink_and_malformed_ignored(self):
        self.write_status('error')
        self.status.chmod(0o666)
        self.assertFalse(self.poll())
        self.status.chmod(0o644)
        self.status.rename(self.base / 'target')
        self.status.symlink_to(self.base / 'target')
        self.assertFalse(self.poll())
        self.status.unlink()
        self.status.write_text('{"state":"fake"}')
        self.status.chmod(0o644)
        self.assertFalse(self.poll())
        self.notify.assert_not_called()

    def test_unwritable_seen_does_not_spam(self):
        self.write_status('error')
        with mock.patch.object(notice, 'save_seen', side_effect=OSError):
            self.assertTrue(self.poll())
            self.assertFalse(self.poll())
        self.assertEqual(self.notify.call_count, 1)

    def test_failed_notification_retried(self):
        self.write_status('error')
        self.notify.return_value = False
        self.assertFalse(self.poll())
        self.assertFalse(self.seen.exists())
        self.notify.return_value = True
        self.assertTrue(self.poll())
        self.assertFalse(self.poll())


if __name__ == '__main__':
    unittest.main()
