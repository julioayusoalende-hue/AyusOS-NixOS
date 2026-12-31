"""Pure local tests; no host QEMU, disk, network or graphical execution."""
import os
from pathlib import Path
import tempfile
import threading
import socket
import stat
from types import SimpleNamespace
import json
import io
import unittest
from unittest.mock import patch
from rc3_vm import check_kvm_access, QMP, keycodes, norm, Lab, Calamares, Hit

class HarnessTests(unittest.TestCase):
    def test_kvm_setup_acl_only_hosted_and_character_device(self):
        node=SimpleNamespace(st_mode=stat.S_IFCHR)
        with patch.dict(os.environ,{},clear=True),patch('rc3_vm.os.open',side_effect=PermissionError),patch('rc3_vm.subprocess.run') as cmd:
            with self.assertRaisesRegex(RuntimeError,'non-hosted'):
                check_kvm_access()
            cmd.assert_not_called()
        env={'GITHUB_ACTIONS':'true','RUNNER_ENVIRONMENT':'github-hosted'}
        with patch.dict(os.environ,env,clear=True),patch('rc3_vm.os.open',side_effect=[PermissionError,3]),patch('rc3_vm.os.fstat',return_value=node),patch('rc3_vm.os.lstat',return_value=node),patch('rc3_vm.os.close'),patch('rc3_vm.subprocess.run') as cmd:
            check_kvm_access()
            cmd.assert_called_once_with(['sudo','-n','setfacl','-m',f'u:{os.getuid()}:rw','/dev/kvm'],check=True,timeout=10)
        with patch.dict(os.environ,env,clear=True),patch('rc3_vm.os.open',side_effect=PermissionError),patch('rc3_vm.os.lstat',return_value=SimpleNamespace(st_mode=stat.S_IFLNK)),patch('rc3_vm.subprocess.run') as cmd:
            with self.assertRaisesRegex(RuntimeError,'non-character'):
                check_kvm_access()
            cmd.assert_not_called()
        with patch.dict(os.environ,env,clear=True),patch('rc3_vm.os.open',return_value=3),patch('rc3_vm.os.fstat',return_value=node),patch('rc3_vm.os.close'),patch('rc3_vm.subprocess.run') as cmd:
            check_kvm_access()
            cmd.assert_not_called()

    def test_serial_command_keeps_graphics_active(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as d:
            serial=Path(d)/'serial';serial.write_text('')
            recorded=[]
            def send(payload,token):
                recorded.append((payload,token))
            def wait(marker,timeout,start):
                return 'LIVE_GUI_STILL_ACTIVE\n'+recorded[-1][1]+':0\n'
            lab=SimpleNamespace(root_tty=False,control=object(),mode='installed',serial=serial,send_control=send,wait_serial=wait)
            with patch.object(Lab,'enter_root_tty',side_effect=AssertionError('Must not switch VT')):
                self.assertIn('LIVE_GUI_STILL_ACTIVE',Lab.run_guest(lab,'echo LIVE_GUI_STILL_ACTIVE',marker='LIVE_GUI_STILL_ACTIVE'))
            self.assertFalse(lab.root_tty)
            self.assertEqual(lab.last_guest_rc,0)

    def test_keymap(self):
        self.assertEqual(list(keycodes("rc3-lab-only","us")),
                         ["r","c","3","minus","l","a","b","minus","o","n","l","y"])
        self.assertEqual(list(keycodes("rc3-lab-only","es")),
                         ["r","c","3","slash","l","a","b","slash","o","n","l","y"])
        self.assertEqual(list(keycodes("A+B=/","us")),
                         ["shift-a","shift-equal","shift-b","equal","slash"])
        with self.assertRaises(ValueError): list(keycodes("á"))
        self.assertEqual(norm("Contraseña   UBICACIÓN"),"contrasena ubicacion")

    def test_runner_gate(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaisesRegex(RuntimeError,'GitHub-hosted'):
                Lab('nonexistent','kde','nonexistent','nonexistent')
        with self.assertRaises(ValueError):
            Lab('nonexistent','bogus','nonexistent','nonexistent')

    def test_qmp_id_and_events(self):
        # The cloud sandbox denies socket creation; mock the transport
        # rather than changing sandbox permissions. Real QMP is exercised
        # only by the actual hosted VM.
        class FakeSocket:
            def __init__(self):
                self.stream=io.BytesIO(
                    b'{"QMP":{"version":{},"capabilities":[]}}\n'
                    b'{"event":"TEST"}\n'
                    b'{"id":1,"return":{}}\n'
                    b'{"event":"TEST"}\n'
                    b'{"id":2,"return":{"status":"running"}}\n'
                    + b'{"event":"TEST"}\n'
                    + b''.join(json.dumps({'id':i,'return':{}}).encode()+b'\n' for i in range(3,14)))
                self.sent=[]
                self.closed=False
            def settimeout(self,t): pass
            def connect(self,p): pass
            def makefile(self,m): return self.stream
            def sendall(self,data): self.sent.append(json.loads(data))
            def close(self): self.closed=True
        transport=FakeSocket()
        with patch("rc3_vm.socket.socket",return_value=transport):
            q=QMP('/synthetic-qmp')
            self.assertEqual(q.cmd('query-status'),{'status':'running'})
            q.cmd('set_link',name='ethernet0',up=False)
            q.cmd('set_link',name='ethernet0',up=True)
            q.cmd('cont')
            q.cmd('screendump',filename='/synthetic-screen.ppm')
            q.hmp('savevm rc3-synthetic')
            q.key('ret')
            q.mouse(10,20,1280,720)
            q.cmd('system_powerdown')
            q.cmd('quit')
            self.assertEqual([x['execute'] for x in transport.sent],
                ['qmp_capabilities','query-status','set_link','set_link','cont',
                 'screendump','human-monitor-command','human-monitor-command',
                 'input-send-event','input-send-event','input-send-event',
                 'system_powerdown','quit'])
            self.assertEqual([x['id'] for x in transport.sent],list(range(1,14)))
            self.assertEqual(transport.sent[2]['arguments'],{'name':'ethernet0','up':False})
            self.assertEqual(transport.sent[3]['arguments'],{'name':'ethernet0','up':True})
            self.assertEqual(transport.sent[5]['arguments'],{'filename':'/synthetic-screen.ppm'})
            self.assertEqual(transport.sent[6]['arguments'],{'command-line':'savevm rc3-synthetic'})
            self.assertEqual(transport.sent[7]['arguments'],{'command-line':'sendkey ret 35'})
            self.assertEqual(transport.sent[10]['arguments']['events'][0]['data']['down'],False)
            q.close()
            self.assertTrue(transport.closed)
            self.assertTrue(transport.stream.closed)

if __name__=='__main__':unittest.main()

