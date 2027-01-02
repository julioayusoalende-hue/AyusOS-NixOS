"""Non-destructive tests for installation preparation and the upstream adapter."""
from pathlib import Path
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import ast
import types
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'installer'))
from target import prepare_target, fix_hardware_subvolumes


class InstallerTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT.parent / 'scratch'
        scratch.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.payload = self.work / 'payload'
        self.payload.mkdir()
        (self.payload / 'flake.lock').write_text(json.dumps({
            'nodes': {'nixpkgs': {'locked': {'rev': 'test-revision'}}}}))
        self.target = self.work / 'destination'
        self.target.mkdir()

    def _flatpak_module(self):
        spec = importlib.util.spec_from_file_location(
            'installer_flatpaks', ROOT / 'installer/modules/ayusos-default-flatpaks/main.py')
        module = importlib.util.module_from_spec(spec)
        fake = types.SimpleNamespace(globalstorage=types.SimpleNamespace(value=lambda _: str(self.target)))
        with patch.dict(sys.modules, {'libcalamares': fake}):
            spec.loader.exec_module(module)
        (self.target / 'etc').mkdir()
        (self.target / 'etc/NIXOS').touch()
        return module

    def test_flatpak_preinstall_target_only_bounded_and_retry(self):
        module = self._flatpak_module()
        state = self.target / 'var/lib/ayusos'
        with patch.object(module.os.path, 'ismount', return_value=True), patch.object(module.subprocess, 'run', return_value=subprocess.CompletedProcess([], 124)) as execute:
            self.assertFalse(module.provision(self.target))
            self.assertTrue((state / 'default-flatpaks-pending').is_file())
            self.assertFalse((state / 'default-flatpaks-installed').exists())
            command = execute.call_args.args[0]
            self.assertIn('20m', command)
            self.assertIn('--kill-after=15s', command)
            self.assertEqual(command[command.index('--root') + 1], str(self.target))
            self.assertIn('-i', command)
            self.assertIn('STATE_DIRECTORY=/var/lib/ayusos', command)
            self.assertTrue(command[-1].endswith('/ayusos-install-default-flatpaks'))
            self.assertIsNone(module.run())  # failure does not invalidate OS
        with patch.object(module.os.path, 'ismount', return_value=True), patch.object(module.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as execute:
            self.assertFalse(module.provision(self.target))  # false success rejected
            (state / 'default-flatpaks-installed').touch()
            self.assertTrue(module.provision(self.target))

    def test_flatpak_preinstall_rejects_live_and_captured_factory(self):
        module = self._flatpak_module()
        state = self.target / 'var/lib/ayusos/factory'
        state.mkdir(parents=True)
        (state / 'manifest.json').write_text('{}')
        with patch.object(module.os.path, 'ismount', return_value=True), patch.object(module.subprocess, 'run') as execute:
            for path in ('/', self.target):
                with self.assertRaises(ValueError):
                    module.provision(path)
            execute.assert_not_called()

    @unittest.skipUnless(os.environ.get('AYUSOS_PCI_IDS'), 'Set pinned hwdata path')
    def test_graphics_profiles(self):
        from target import graphics_config
        devices = self.work / 'pci'
        def add(slot, vendor, device, kind='030000'):
            path = devices / slot
            path.mkdir(parents=True)
            for name, value in [('class', kind), ('vendor', vendor), ('device', device)]:
                (path / name).write_text('0x' + value + '\n')
            return path
        def detect():
            return graphics_config(devices, Path(os.environ['AYUSOS_PCI_IDS']))
        add('0000:01:00.1', '10de', '2684', '040300')
        self.assertEqual(detect(), '')
        gpu = add('0000:0a:00.0', '10de', '1180', '030200')
        self.assertEqual(detect(), '')
        for chip in ('1b80', '1c82'):
            (gpu / 'device').write_text(chip)
            self.assertIn('nvidia-580', detect())
        for chip in ('1e04', '2484', '2684', '2b85'):
            (gpu / 'device').write_text(chip)
            self.assertIn('nvidia-open', detect())
        primary = add('0000:00:02.0', '8086', '1234')
        (primary / 'boot_vga').write_text('1')
        self.assertIn('intelBusId = "PCI:0:2:0"', detect())
        self.assertIn('nvidiaBusId = "PCI:10:0:0"', detect())
        (primary / 'vendor').write_text('1002')
        self.assertIn('amdgpuBusId', detect())
        (primary / 'boot_vga').write_text('0')
        self.assertEqual(detect(), '')

    def test_desktop_profiles_and_lock(self):
        for choice, name in [('plasma6', 'kde'), ('xfce', 'xfce')]:
            prepare_target(self.target, choice, self.payload)
            config = self.target / 'etc/nixos'
            self.assertIn(f'./ayusos/modules/{name}.nix', (config / 'ayusos-profile.nix').read_text())
            self.assertIn('nixos-26.11', (config / 'flake.nix').read_text())
            lock = json.loads((config / 'flake.lock').read_text())
            self.assertEqual(lock['nodes']['root']['inputs'], {'nixpkgs': 'nixpkgs'})
            self.assertEqual(lock['nodes']['nixpkgs']['locked']['rev'], 'test-revision')

    def test_reject_live_root_and_unknown_desktop(self):
        for root, choice in [('/', 'plasma6'), (self.target, 'gnome')]:
            with self.assertRaises(ValueError):
                prepare_target(root, choice, self.payload)
        self.assertFalse((self.target / 'etc').exists())

    def test_btrfs_keeps_uuid_and_corrects_subvolume_after_device_semicolon(self):
        old = '''fileSystems."/" = {
      device = "/dev/disk/by-uuid/abc";
      fsType = "btrfs";
      options = [ "subvol=/" "compress=zstd:1" ];
    };
    fileSystems."/home" = {
      device = "/dev/disk/by-uuid/def";
      fsType = "ext4";
    };'''
        fixed = fix_hardware_subvolumes(old)
        self.assertIn('"subvol=@"', fixed)
        self.assertIn('"compress=zstd:1"', fixed)
        self.assertIn('/dev/disk/by-uuid/abc', fixed)
        self.assertIn(old[old.index('    fileSystems."/home"'):], fixed)
        self.assertEqual(fix_hardware_subvolumes(fixed), fixed)

    def test_missing_btrfs_options_and_separate_home(self):
        old = '''fileSystems."/home" = {
      device = "/dev/disk/by-uuid/home";
      fsType = "btrfs";
    };'''
        self.assertIn('options = [ "subvol=@home" ];', fix_hardware_subvolumes(old))

    @unittest.skipUnless(os.environ.get('AYUSOS_UPSTREAM_BACKEND'), 'Set pinned upstream backend path')
    def test_upstream_patch_and_preflight_order(self):
        import yaml
        backend = Path(os.environ['AYUSOS_UPSTREAM_BACKEND'])
        patched = self.work / 'main.py'
        shutil.copyfile(backend, patched)
        subprocess.run([sys.executable, str(ROOT / 'installer/patch_backend.py'), str(patched)], check=True)
        tree = ast.parse(patched.read_text())
        values = {n.targets[0].id: n.value.value for n in tree.body
                  if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
                  and isinstance(n.value, ast.Constant)}
        self.assertEqual(values['cfgplasma6'], '')
        self.assertEqual(values['cfgxfce'], '')
        self.assertEqual(values['cfgfirefox'], '')
        self.assertIn('boot.loader.grub.efiSupport = true;', values['cfgbootefi'])
        self.assertIn('boot.loader.grub.device = "nodev";', values['cfgbootefi'])
        self.assertNotIn('systemd-boot', values['cfgbootefi'])
        self.assertIn('./ayusos-profile.nix', values['cfghead'])
        self.assertIn('"--flake"', patched.read_text())
        stage = self.work / 'extension'
        shutil.copytree(backend.parents[2] / 'config', stage / 'config')
        for item in stage.rglob('*'):
            item.chmod(0o755 if item.is_dir() else 0o644)
        subprocess.run([sys.executable, str(ROOT / 'installer/configure.py'), str(stage)], check=True)
        settings = yaml.safe_load((stage / 'config/settings.conf').read_text())
        jobs = settings['sequence'][1]['exec']
        self.assertLess(jobs.index('ayusos-preflight'), jobs.index('partition'))
        self.assertTrue(settings['prompt-install'])
        self.assertLess(jobs.index('users'), jobs.index('ayusos-factory'))
        self.assertLess(jobs.index('nixos'), jobs.index('ayusos-default-flatpaks'))
        self.assertLess(jobs.index('users'), jobs.index('ayusos-default-flatpaks'))
        self.assertLess(jobs.index('ayusos-default-flatpaks'), jobs.index('ayusos-factory'))
        self.assertLess(jobs.index('ayusos-factory'), jobs.index('umount'))
        partition = yaml.safe_load((stage / 'config/modules/partition.conf').read_text())
        self.assertEqual(partition['defaultFileSystemType'], 'btrfs')
        desktops = yaml.safe_load((stage / 'config/modules/packagechooser.conf').read_text())
        self.assertEqual([x['id'] for x in desktops['items']], ['plasma6', 'xfce'])
        self.assertEqual([x['screenshot'] for x in desktops['items']], ['kde.png', 'xfce.png'])
        for item in desktops['items']:
            shot = ROOT / 'installer/branding/ayusos' / item['screenshot']
            self.assertTrue(shot.read_bytes().startswith(bytes.fromhex('89504e470d0a1a0a')))


if __name__ == '__main__':
    unittest.main()
