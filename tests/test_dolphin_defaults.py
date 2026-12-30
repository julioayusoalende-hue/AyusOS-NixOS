"""Dolphin 26.08.3 / KIO 6.32 initial settings and preservation regression checks.

When native kwriteconfig6/kreadconfig6 are available, exercise real KConfig.
A lightweight writer is used only for shell-logic tests outside the Nix closure.
"""
from pathlib import Path
import configparser
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def ini(path):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = str
    cfg.read(path)
    return cfg


class DolphinDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "user home"
        self.home.mkdir()
        self.env = os.environ.copy()
        self.env['HOME'] = str(self.home)
        for name in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CONFIG_DIRS', 'XDG_DATA_DIRS'):
            self.env.pop(name, None)
        self.env['XDG_CONFIG_DIRS'] = str(Path(self.temp.name) / 'no-system-config')
        self.native = bool(shutil.which('kwriteconfig6') and shutil.which('kreadconfig6'))
        if os.environ.get('AYUSOS_REQUIRE_NATIVE_KCONFIG'):
            self.assertTrue(self.native, 'native KConfig utilities not available')
        if not self.native:
            bindir = Path(self.temp.name) / 'bin'
            bindir.mkdir()
            writer = bindir / 'kwriteconfig6'
            # The shell tests verify the exact CLI contract separately from the
            # KConfig binary. Native Nix check does not use this fallback.
            writer.write_text('''#!/usr/bin/env python3
import configparser, pathlib, sys
args = sys.argv[1:]
assert args[0::2][:3] == ['--file', '--group', '--key'], args
path, group, key, value = args[1], args[3], args[5], args[6]
cfg = configparser.ConfigParser(interpolation=None)
cfg.optionxform = str
cfg.read(path)
if not cfg.has_section(group): cfg.add_section(group)
cfg[group][key] = value
with open(path, 'w') as stream: cfg.write(stream)
''')
            writer.chmod(0o700)
            self.env['PATH'] = str(bindir) + os.pathsep + self.env['PATH']

    def run_trash_init(self):
        subprocess.run(['bash', str(ROOT / 'scripts/dolphin-trash-defaults.sh')],
                       env=self.env, check=True, capture_output=True)

    def assert_trash(self, config_file, trash_dir):
        expected = {
            'UseTimeLimit': 'false', 'Days': '7', 'UseSizeLimit': 'true',
            'Percent': '0.01', 'LimitReachedAction': '0',
        }
        if self.native:
            for key, value in expected.items():
                result = subprocess.check_output([
                    'kreadconfig6', '--file', str(config_file), '--group', str(trash_dir),
                    '--key', key], env=self.env, text=True).strip()
                self.assertEqual(value, result, key)
        else:
            self.assertEqual(expected, dict(ini(config_file)[str(trash_dir)]))
        self.assertEqual(stat.S_IMODE(config_file.stat().st_mode), 0o600)

    def test_exact_dolphin_configuration(self):
        cfg = ini(ROOT / 'config/dolphinrc')
        self.assertEqual({
            'RememberOpenedTabs': 'false', 'OpenExternallyCalledFolderInNewTab': 'false',
            'ShowFullPathInTitlebar': 'false', 'FilterBar': 'false',
            'AlwaysShowTabBar': 'false', 'ShowCloseButtonOnTabs': 'true',
            'TabStyle': 'AutoSize', 'OpenNewTabAfterLastTab': 'false',
            'CloseSplitViewChoice': 'ActiveView', 'SplitView': 'false',
        }, dict(cfg['General']))
        self.assertEqual({name: 'true' for name in [
            'ShowOpenInNewTab', 'ShowOpenInNewWindow', 'ShowOpenInSplitView',
            'ShowOpenTerminal', 'ShowAddToPlaces', 'ShowViewMode',
            'ShowCopyToOtherSplitView', 'ShowCopyLocation', 'ShowDuplicateHere',
        ]}, dict(cfg['ContextMenu']))
        # The imported branding already enables Delete without adding or
        # altering unrelated service actions/version-control plugins.
        self.assertEqual(ini(ROOT / 'assets/rolling/kdeglobals')['KDE']['ShowDeleteCommand'], 'true')
        self.assertEqual(set(cfg.sections()), {'General', 'ContextMenu'})

    def test_home_default_trash(self):
        self.run_trash_init()
        config_file = self.home / '.config/ktrashrc'
        self.assert_trash(config_file, self.home / '.local/share/Trash')
        old = config_file.read_bytes()
        self.run_trash_init()
        self.assertEqual(old, config_file.read_bytes())
        self.assertEqual(list(config_file.parent.glob('.ayusos-ktrashrc.*')), [])

    def test_custom_xdg_paths(self):
        config = self.home / 'my config'
        data = self.home / 'my data'
        self.env['XDG_CONFIG_HOME'] = str(config)
        self.env['XDG_DATA_HOME'] = str(data) + '/redundant/../'
        self.run_trash_init()
        self.assert_trash(config / 'ktrashrc', data / 'Trash')
        self.assertFalse((self.home / '.config/ktrashrc').exists())

    def test_existing_settings_not_touched(self):
        config = self.home / '.config'
        config.mkdir()
        path = config / 'ktrashrc'
        custom = b'[/some/location/Trash]\nUseTimeLimit=true\nDays=13\nPercent=20\n'
        path.write_bytes(custom)
        self.run_trash_init()
        self.assertEqual(custom, path.read_bytes())

    def test_existing_symlink_not_touched_even_if_dangling(self):
        config = self.home / '.config'
        config.mkdir()
        path = config / 'ktrashrc'
        dest = self.home / 'managed-settings'
        path.symlink_to(dest)
        self.run_trash_init()
        self.assertEqual(path.readlink(), dest)
        self.assertFalse(dest.exists())


if __name__ == '__main__':
    unittest.main()
