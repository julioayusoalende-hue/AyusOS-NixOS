"""New installer mode normalization; readonly synthetic payload, no target host."""
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'installer'))
import target as I

class InstallerModes(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.payload=self.root/'payload';self.payload.mkdir()
        (self.payload/'config').mkdir()
        (self.payload/'scripts').mkdir()
        (self.payload/'config/managed-packages.json').write_text('[]\n')
        (self.payload/'config/kwinrc').write_text('test\n')
        (self.payload/'config/alias').symlink_to('kwinrc')
        (self.payload/'scripts/tool').write_text('#!/bin/sh\nexit 0\n')
        (self.payload/'flake.lock').write_text(json.dumps({'nodes':{'nixpkgs':{'locked':{'rev':'synthetic'}}}}))
        self.target=self.root/'target';self.target.mkdir()
        self.addCleanup(self.writable_payload)
    def writable_payload(self):
        self.payload.chmod(0o755)
        for path in self.payload.rglob('*'):
            if not path.is_symlink():path.chmod(0o755 if path.is_dir() else 0o644)
    def readonly(self):
        for path in self.payload.rglob('*'):
            if not path.is_symlink():path.chmod(0o555 if path.is_dir() or path.name=='tool' else 0o444)
        self.payload.chmod(0o555)
    def install(self,desktop='xfce'):
        with patch.object(I,'graphics_config',return_value=''):
            I.prepare_target(self.target,desktop,self.payload)
    def test_exact_storelike_modes_only_new_source(self):
        self.readonly()
        cfg=self.target/'etc/nixos';cfg.mkdir(parents=True)
        hw=cfg/'hardware-configuration.nix';hw.write_text('# local hardware');hw.chmod(0o600)
        self.install()
        src=cfg/'ayusos'
        self.assertEqual(stat.S_IMODE((src/'config/managed-packages.json').stat().st_mode),0o644)
        self.assertEqual(stat.S_IMODE((src/'config').stat().st_mode),0o755)
        self.assertEqual(stat.S_IMODE((src/'scripts/tool').stat().st_mode),0o755)
        self.assertFalse((src/'config/alias').is_symlink())
        self.assertEqual((src/'config/alias').read_bytes(),(self.payload/'config/kwinrc').read_bytes())
        self.assertEqual(stat.S_IMODE(hw.stat().st_mode),0o600);self.assertEqual(hw.read_text(),'# local hardware')
        self.assertEqual(stat.S_IMODE((cfg/'flake.lock').stat().st_mode),0o644)
        self.assertEqual(stat.S_IMODE((self.payload/'config/managed-packages.json').stat().st_mode),0o444)
        self.install('plasma6') # exact installer retry can choose other desktop
    def test_existing_modified_managed_source_refused_unchanged(self):
        self.install();f=self.target/'etc/nixos/ayusos/config/managed-packages.json'
        f.write_text('["custom"]\n');f.chmod(0o600)
        with self.assertRaises(ValueError):self.install()
        self.assertEqual(f.read_text(),'["custom"]\n');self.assertEqual(stat.S_IMODE(f.stat().st_mode),0o600)
    def test_custom_profile_and_symlink_refused(self):
        self.install();f=self.target/'etc/nixos/ayusos-profile.nix';f.write_text('# local custom config')
        with self.assertRaises(ValueError):self.install()
        self.assertEqual(f.read_text(),'# local custom config')
        f.unlink();f.symlink_to(self.payload/'config/kwinrc')
        with self.assertRaises(ValueError):self.install()
        self.assertEqual((self.payload/'config/kwinrc').read_text(),'test\n')
    def test_external_source_symlink_refused_before_publish(self):
        (self.payload/'config/alias').unlink();outside=self.root/'PRIVATE';outside.write_text('private')
        (self.payload/'config/alias').symlink_to(outside)
        with self.assertRaises(ValueError):self.install()
        self.assertFalse((self.target/'etc/nixos/ayusos').exists())
        self.assertEqual(outside.read_text(),'private')
    def test_target_directory_symlink_refused_without_following(self):
        outside=self.root/'outside';outside.mkdir()
        (self.target/'etc').symlink_to(outside,target_is_directory=True)
        with self.assertRaises(ValueError):self.install()
        self.assertEqual(list(outside.iterdir()),[])

if __name__=='__main__':unittest.main()
