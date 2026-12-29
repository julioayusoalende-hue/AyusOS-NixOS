import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

source = Path(__file__).resolve().parents[1] / 'packages/store/native.py'
spec = importlib.util.spec_from_file_location('native', source)
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


class StoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        native.ROOT = Path(tmp.name) / 'nixos'
        native.ROOT.mkdir()
        self.state = native.ROOT / native.STATE
        self.state.write_text('[]')

    @patch.object(native.subprocess, 'run')
    def test_select_and_remove(self, run):
        def rebuild(command, cwd, check):
            self.assertEqual(command[:2], ['nixos-rebuild', 'boot'])
            self.assertTrue(check)
            self.assertNotEqual((Path(cwd) / 'config' / native.STATE).read_text(),
                                self.state.read_text())
        run.side_effect = rebuild
        native.change('add', 'vlc')
        self.assertEqual(json.loads(self.state.read_text()), ['vlc'])
        native.change('remove', 'vlc')
        self.assertEqual(json.loads(self.state.read_text()), [])

    @patch.object(native.subprocess, 'run')
    def test_failure_leaves_selection(self, run):
        run.side_effect = subprocess.CalledProcessError(1, 'nixos-rebuild')
        with self.assertRaises(subprocess.CalledProcessError):
            native.change('add', 'inkscape')
        self.assertEqual(self.state.read_text(), '[]')

    @patch.object(native.subprocess, 'run')
    def test_reject_unknown_or_stale(self, run):
        for args in [('add', '../test'), ('remove', 'vlc'), ('other', 'vlc')]:
            with self.assertRaises(ValueError):
                native.change(*args)
        run.assert_not_called()
