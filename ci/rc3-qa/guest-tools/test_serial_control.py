"""Pure allowlist tests: no serial, root, guest, disk, or systemd operations."""
import unittest
import serial_control as s
ID='4'*32
REQ='RC3REQ '+ID
class TestProtocol(unittest.TestCase):
    def test_allowed(self):
        for op in s.OPS:self.assertEqual(s.parse_request(REQ+' '+op),(ID,op,None))
        for op,phases in [('apps',s.APPS),('security',s.SECURITY),('cut',s.CUTS)]:
            for phase in phases:self.assertEqual(s.parse_request(REQ+' '+op+' '+phase),(ID,op,phase))
    def test_injection_and_invalid(self):
        for request in [REQ+' apps core;id',REQ+' apps ../core',REQ+' apps "core"',REQ+' apps core extra',REQ+' security cut-update',REQ+' cut backup',REQ+' shutdown now',REQ+' apps',REQ+' shell',REQ+' boot-id\r',REQ+' apps core\nshutdown','x apps core',REQ+' apps '+('x'*200)]:
            with self.subTest(request=request),self.assertRaises(ValueError):s.parse_request(request)
    def test_fixed_argv(self):
        self.assertEqual(s.command_for('kde','apps','core'),['bash','/mnt/guest/apps/rc3_apps.sh','kde','core'])
        self.assertEqual(s.command_for('xfce','manual-install',None),['sh','/mnt/guest/manual-install/run-manual-install.sh','xfce','--confirm-fresh-disposable','RC3-LAB-ONLY'])
    def test_mode(self):
        s.check_mode('cut','cut-keep',True)
        s.check_mode('cut','cut-update',False)
        for arguments in [('apps','core',True),('manual-install',None,False),('security','backup',True),('security','wrong-esp',False)]:
            with self.assertRaises(RuntimeError):s.check_mode(*arguments)
    def test_disk_guards(self):
        rows=[dict(name='vda',type='disk',serial='ayusos-rc3-kde-main'),dict(name='vdb',type='disk',serial='ayusos-rc3-kde-bak'),dict(name='sr0',type='rom',serial=None)]
        s.validate_disks(rows,'kde')
        with self.assertRaises(RuntimeError):s.validate_disks(rows,'xfce')
        with self.assertRaises(RuntimeError):s.validate_disks(rows+[dict(name='sda',type='disk',serial='host')],'kde')
if __name__=='__main__':unittest.main()
