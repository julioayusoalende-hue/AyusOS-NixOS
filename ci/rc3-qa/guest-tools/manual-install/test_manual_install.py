"""Pure safety/schema checks; no device commands or installation."""
import hashlib
from pathlib import Path
import tempfile
import unittest
import manual_install as m

class TestManual(unittest.TestCase):
    def test_exact_disks(self):
        rows=[dict(name='vda',type='disk',serial='ayusos-rc3-kde-main'),dict(name='vdb',type='disk',serial='ayusos-rc3-kde-bak'),dict(name='sr0',type='rom',serial=None)]
        self.assertEqual(len(m.validate_disk_rows(rows,'kde')),2)
        for bad in (rows[:1],rows+[dict(name='sda',type='disk',serial='real')],rows[:-1]+[dict(name='sdb',type='disk',serial='ayusos-rc3-kde-bak')]):
            with self.assertRaises(RuntimeError):m.validate_disk_rows(bad,'kde')
        with self.assertRaises(RuntimeError):m.validate_disk_rows(rows,'xfce')

    def test_fixed_payload(self):
        path='/nix/store/'+'a'*32+'-source'
        self.assertEqual(m.extract_payload('prepare_target(x,y,'+repr(path)+')'),Path(path))
        for bad in ('prepare_target(x,y,z)','prepare_target(x,y,"/tmp/fake")','prepare_target(x,y,"'+path+'");prepare_target(x,y,"'+path+'")'):
            with self.assertRaises(RuntimeError):m.extract_payload(bad)

    def test_source_bytes_and_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/'a').write_bytes(b'hello');(p/'b').symlink_to('a')
            rec={'a':dict(mode='100644',sha256=hashlib.sha256(b'hello').hexdigest()),'b':dict(mode='120000',sha256=hashlib.sha256(b'a').hexdigest())}
            m.verify_source(p,rec)
            (p/'a').write_bytes(b'changed')
            with self.assertRaises(RuntimeError):m.verify_source(p,rec)
            with self.assertRaises(RuntimeError):m.verify_source(p,{'../outside':rec['a']})

    def test_hardware_confines_disks(self):
        uuid='12345678-1234-1234-1234-123456789abc'
        cfg=m.build_config('fileSystems."/" = { device = "/dev/mapper/rc3manual"; };',uuid)
        self.assertIn('boot.initrd.luks.devices.rc3manual.device',cfg)
        self.assertIn('users.users.rc3test',cfg)
        self.assertNotIn('Rc3LabOnly',cfg)
        with self.assertRaises(RuntimeError):m.build_config('boot.initrd.luks.devices.extra.device = "other";',uuid)
        with self.assertRaises(RuntimeError):m.build_config('fileSystems."/data".device = "/dev/vdb1";',uuid)
        with self.assertRaises(RuntimeError):m.build_config('boot.initrd.luks.devices.rc3manual.device = "bad";',uuid)

    def test_manifest(self):
        entries=m.manifest()
        self.assertEqual(len(entries),181)
        self.assertIn('flake.lock',entries)
        self.assertIn('installer/target.py',entries)
        self.assertIn('installer/modules/ayusos-default-flatpaks/main.py',entries)

if __name__=='__main__':unittest.main()
