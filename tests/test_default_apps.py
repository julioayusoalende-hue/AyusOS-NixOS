import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/install-default-flatpaks.sh'
QBIT = 'org.qbittorrent.qBittorrent'
WRITER = 'org.kde.isoimagewriter'


class DefaultFlatpaksTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / 'state'
        self.state.mkdir()
        self.apps = self.root / 'apps'
        self.apps.mkdir()
        mock = self.root / 'flatpak'
        bash = shutil.which('bash')
        self.assertIsNotNone(bash)
        mock.write_text(f'#!{bash}\n' + '''set -eu
printf '%s\\n' "$*" >> calls
app="${@: -1}"
case "$1" in
  info) test -f "apps/$app" ;;
  remote-add) test ! -f offline ;;
  remotes) if test -f remotes; then cat remotes; else printf 'flathub\\thttps://dl.flathub.org/repo/\\tsystem\\n'; fi ;;
  install)
    test ! -f "fail-$app" || exit 1
    if test ! -f "empty-$app"; then touch "apps/$app"; fi ;;
  *) exit 2 ;;
esac
''')
        mock.chmod(0o755)

    def run_install(self):
        result = subprocess.run(['bash', '-euo', 'pipefail', SCRIPT], cwd=self.root,
                              env=dict(os.environ, STATE_DIRECTORY=str(self.state),
                                       PATH=f'{self.root}:{os.environ["PATH"]}'),
                              capture_output=True, text=True)
        # A missing mock interpreter is a broken test, not a valid offline case.
        self.assertNotIn('bad interpreter', result.stderr)
        self.assertNotIn('cannot execute: required file not found', result.stderr)
        return result

    def has_marker(self, app):
        return (self.state / f'default-flatpak-{app}-installed').is_file()

    def complete(self):
        return (self.state / 'default-flatpaks-installed').is_file()

    def calls(self):
        return (self.root / 'calls').read_text().splitlines()

    def test_offline_then_reconnect(self):
        (self.root / 'offline').touch()
        self.assertNotEqual(self.run_install().returncode, 0)
        self.assertFalse(self.complete())
        self.assertTrue((self.state / "default-flatpaks-pending").is_file())
        self.assertFalse(self.has_marker(QBIT))
        self.assertFalse(self.has_marker(WRITER))
        self.assertFalse(self.apps.joinpath(QBIT).exists())
        (self.root / 'offline').unlink()
        self.assertEqual(self.run_install().returncode, 0)
        self.assertTrue(self.complete())
        self.assertFalse((self.state / "default-flatpaks-pending").exists())
        for app in (QBIT, WRITER):
            self.assertTrue(self.has_marker(app))
            self.assertTrue(self.apps.joinpath(app).exists())
            self.assertIn(f'install --system --noninteractive --assumeyes flathub {app}', self.calls())

    def test_partial_failure_does_not_restore_deliberate_uninstall(self):
        fault = self.root / f'fail-{WRITER}'
        fault.touch()
        self.assertNotEqual(self.run_install().returncode, 0)
        self.assertTrue(self.has_marker(QBIT))
        self.assertFalse(self.has_marker(WRITER))
        self.assertFalse(self.complete())
        self.apps.joinpath(QBIT).unlink()
        fault.unlink()
        self.assertEqual(self.run_install().returncode, 0)
        self.assertTrue(self.complete())
        self.assertFalse(self.apps.joinpath(QBIT).exists())
        self.assertTrue(self.has_marker(WRITER))
        self.assertEqual(self.calls().count(f'install --system --noninteractive --assumeyes flathub {QBIT}'), 1)

    def test_after_complete_no_flatpak_invocation(self):
        self.assertEqual(self.run_install().returncode, 0)
        for app in (QBIT, WRITER):
            self.apps.joinpath(app).unlink()
        calls = self.calls()
        self.assertEqual(self.run_install().returncode, 0)
        self.assertEqual(calls, self.calls())
        self.assertFalse(any(self.apps.iterdir()))

    def test_existing_system_app_not_replaced(self):
        self.apps.joinpath(QBIT).touch()
        self.assertEqual(self.run_install().returncode, 0)
        self.assertTrue(self.has_marker(QBIT))
        self.assertNotIn(f'install --system --noninteractive --assumeyes flathub {QBIT}', self.calls())

    def test_successful_command_without_install_is_not_marked(self):
        (self.root / f'empty-{WRITER}').touch()
        self.assertNotEqual(self.run_install().returncode, 0)
        self.assertTrue(self.has_marker(QBIT))
        self.assertFalse(self.has_marker(WRITER))
        self.assertFalse(self.complete())

    def test_foreign_named_remote_or_no_gpg_verify_never_used(self):
        for line in ('flathub\thttps://example.invalid/repo/\tsystem\n',
                     'flathub\thttps://dl.flathub.org/repo/\tsystem,no-gpg-verify\n'):
            with self.subTest(line=line):
                (self.root / 'remotes').write_text(line)
                self.assertNotEqual(self.run_install().returncode, 0)
                self.assertFalse(self.complete())
                self.assertFalse(any(self.apps.iterdir()))
        self.assertFalse(any(x.startswith('install ') for x in self.calls()))


if __name__ == '__main__':
    unittest.main()
