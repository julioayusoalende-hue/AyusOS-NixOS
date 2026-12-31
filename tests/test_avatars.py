import importlib.util
import pathlib
import tempfile
import unittest
from unittest import mock
import os
import types

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('register_avatar', ROOT / 'packages/register-avatar.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class AvatarTest(unittest.TestCase):
    def test_exact_assets(self):
        import hashlib
        for name, digest in {
            'Rolling': '6dc510fb95a2e9ced4d7985ffb01c9e000f3434e689b84fc023fbefabb2d6c3c',
            'Hacker': '2f761bfd2d141725d160c658a0d2d2f8d6e0ca1bd3afa0b8f26fd7d629366fb3',
            'Blason': '1debabc2f1a974d66cb229430118036c46ac640de131d5811c65b45f61ecc709',
        }.items():
            self.assertEqual(hashlib.sha256((ROOT / f'assets/avatars/AyusOS {name}.png').read_bytes()).hexdigest(), digest)

    def test_registration_and_preservation(self):
        default = ROOT / 'assets/avatars/AyusOS Rolling.png'
        for mode in ('empty', 'inherited', 'custom-face', 'custom-icon', 'symlink', 'later-reset'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                home = pathlib.Path(d)
                face = home / '.face'
                state = home / 'state'
                record = ''
                if mode == 'inherited':
                    face.write_bytes(default.read_bytes()); record = str(face)
                elif mode == 'custom-face': face.write_bytes(b'custom')
                elif mode == 'custom-icon': record = '/custom/avatar.png'
                elif mode == 'symlink': face.symlink_to(default)
                elif mode == 'later-reset':
                    (state / 'ayusos').mkdir(parents=True)
                    (state / 'ayusos/avatar-initial-v1').touch()
                calls = []
                def fake_bus(*args):
                    nonlocal record
                    if 'SetIconFile' in args:
                        calls.append(args); record = str(default)
                    return ''
                with mock.patch.object(mod.os, 'getuid', return_value=1000), mock.patch.object(mod.os, 'geteuid', return_value=1000), mock.patch.object(mod.pwd, 'getpwuid', return_value=types.SimpleNamespace(pw_dir=d)), mock.patch.dict(os.environ, {'HOME':d, 'XDG_STATE_HOME':str(state)}), mock.patch.object(mod,'bus',side_effect=fake_bus), mock.patch.object(mod,'icon',side_effect=lambda _:record):
                    mod.register(default)
                    self.assertEqual(len(calls), int(mode in ('empty','inherited')))
                    mod.register(default)
                    self.assertEqual(len(calls), int(mode in ('empty','inherited')))
                if mode == 'custom-face': self.assertEqual(face.read_bytes(),b'custom')
                if mode == 'symlink': self.assertTrue(face.is_symlink())

if __name__ == '__main__': unittest.main()
