import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/install-bazaar.sh'


class BazaarTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.marker = self.root / 'bazaar-installed'
        self.app = self.root / 'installed'
        mock = self.root / 'flatpak'
        mock.write_text("""#!/bin/sh
echo "$@" >> calls
case "$1" in
    info) test -f installed ;;
    override) if test -f existing; then echo GSK_RENDERER=gl; fi ;;
    remote-add) test ! -f offline ;;
    install) test ! -f interrupted && touch installed ;;
    *) exit 2 ;;
esac
""")
        mock.chmod(0o755)

    def install(self, plasma=False):
        return subprocess.run(['bash', '-euo', 'pipefail', SCRIPT], cwd=self.root,
                              env=dict(os.environ, STATE_DIRECTORY=str(self.root),
                                       AYUSOS_SYSFS=str(self.root / "sys"),
                                       AYUSOS_BAZAAR_PLASMA=str(int(plasma)),
                                       PATH=f"{self.root}:{os.environ['PATH']}")).returncode

    def test_retry_and_respect_removal(self):
        for fault in ('offline', 'interrupted'):
            flag = self.root / fault
            flag.touch()
            self.assertNotEqual(self.install(), 0)
            self.assertFalse(self.marker.exists())
            flag.unlink()
        self.assertEqual(self.install(), 0)
        self.assertTrue(self.marker.exists())
        self.assertIn('install --system --noninteractive --assumeyes flathub io.github.kolunmi.Bazaar',
                      (self.root / 'calls').read_text())
        self.app.unlink()
        self.assertEqual(self.install(), 0)
        self.assertFalse(self.app.exists())

    def test_renderer_only_for_unaccelerated_plasma(self):
        card = self.root / 'sys/class/drm/card0/dev'
        features = self.root / 'sys/bus/virtio/drivers/virtio_gpu/virtio0/features'
        card.parent.mkdir(parents=True)
        card.touch()
        features.parent.mkdir(parents=True)
        for plasma, bits, existing, expected in [
            (True, '0010', False, True), (False, '0010', False, False),
            (True, '1010', False, False), (True, '0010', True, False),
            (True, None, False, False),
        ]:
            with self.subTest(plasma=plasma, bits=bits, existing=existing):
                for name in ['calls', 'installed', 'bazaar-installed', 'existing']:
                    (self.root / name).unlink(missing_ok=True)
                if existing:
                    (self.root / 'existing').touch()
                if bits is None:
                    features.unlink()
                else:
                    features.write_text(bits)
                self.assertEqual(self.install(plasma), 0)
                calls = (self.root / 'calls').read_text()
                self.assertEqual('--env=GSK_RENDERER=cairo' in calls, expected)

    def test_already_installed(self):
        self.app.touch()
        self.assertEqual(self.install(), 0)
        self.assertTrue(self.marker.exists())
        self.assertEqual((self.root / 'calls').read_text().splitlines(),
                         ['info --system io.github.kolunmi.Bazaar'])
