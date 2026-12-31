"""Pure local tests; no host QEMU, disk, network or graphical execution."""
import os
from pathlib import Path
import tempfile
import threading
import socket
import json
import io
import unittest
from unittest.mock import patch
from rc3_vm import QMP, keycodes, norm, Lab, Calamares, Hit
from recovery_boot import recovery_config

class HarnessTests(unittest.TestCase):
    def test_keymap(self):
        self.assertEqual(list(keycodes("rc3-lab-only","us")),
                         ["r","c","3","minus","l","a","b","minus","o","n","l","y"])
        self.assertEqual(list(keycodes("rc3-lab-only","es")),
                         ["r","c","3","slash","l","a","b","slash","o","n","l","y"])
        self.assertEqual(list(keycodes("A+B=/","us")),
                         ["shift-a","shift-equal","shift-b","equal","slash"])
        with self.assertRaises(ValueError): list(keycodes("á"))
        self.assertEqual(norm("Contraseña   UBICACIÓN"),"contrasena ubicacion")

    def test_recovery_follows_exact_default_kernel(self):
        cfg="""menuentry 'AyusOS 26.11 - Iniciar AyusOS' --class installer {
          # comment
          terminal_output console
          linux /boot/kernel/bzImage ${isoboot} init=/nix/store/9jdhzjqc9ghdam17x4y2979gd91fr739-nixos-system-ayusos-live-26.11.20261228.c0e0185/init nohibernate root=fstab splash loglevel=4 lsm=landlock,yama,bpf
          initrd /boot/initrd/initrd
        }
        submenu 'Alternative' {
          menuentry 'AyusOS - Iniciar AyusOS' --class installer {
            terminal_output console
            linux /boot/kernel/bzImage ${isoboot} init=/nix/store/9jdhzjqc9ghdam17x4y2979gd91fr739-nixos-system-ayusos-live-26.11.20261228.c0e0185/init root=fstab copytoram
            initrd /boot/initrd/initrd
          }
        }"""
        result,kernel,initrd=recovery_config(cfg)
        self.assertIn('if linux /boot/kernel/bzImage init=/nix/store/9jdhzjqc9ghdam17x4y2979gd91fr739-nixos-system-ayusos-live-26.11.20261228.c0e0185/init nohibernate root=fstab splash loglevel=4 lsm=landlock,yama,bpf ayusos.recovery=1; then',result)
        self.assertNotIn('copytoram',result)
        self.assertNotIn('${isoboot}',result)
        self.assertEqual((kernel,initrd),('/boot/kernel/bzImage','/boot/initrd/initrd'))
        for bad in (cfg.replace('root=fstab','root=/dev/vda2'),cfg.replace('nohibernate','oops;halt'),cfg.replace('ayusos-live','rc3test'),cfg.replace('terminal_output console','unknown'),cfg.replace('Iniciar AyusOS','Installed')):
            with self.assertRaises(ValueError):recovery_config(bad)

    def test_runner_gate(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaisesRegex(RuntimeError,'GitHub-hosted'):
                Lab('nonexistent','kde','nonexistent','nonexistent')
        with self.assertRaises(ValueError):
            Lab('nonexistent','bogus','nonexistent','nonexistent')

    def test_exact_kvm_reopen(self):
        import stat
        from types import SimpleNamespace
        lab=Lab.__new__(Lab)
        with patch("rc3_vm.os.stat",return_value=SimpleNamespace(st_mode=stat.S_IFCHR)), \
             patch("rc3_vm.os.open",side_effect=[PermissionError(),7]) as opened, \
             patch("rc3_vm.os.close") as closed, \
             patch("rc3_vm.os.getuid",return_value=1001), \
             patch("rc3_vm.subprocess.run") as command, \
             patch.dict(os.environ,{"GITHUB_ACTIONS":"true","RUNNER_ENVIRONMENT":"github-hosted"},clear=True):
            lab.ensure_kvm()
            command.assert_called_once_with(["sudo","setfacl","-m","u:1001:rw","/dev/kvm"],check=True)
            self.assertEqual(opened.call_count,2);closed.assert_called_once_with(7)
        with patch("rc3_vm.os.stat",return_value=SimpleNamespace(st_mode=stat.S_IFCHR)), \
             patch("rc3_vm.os.open",side_effect=PermissionError()), \
             patch("rc3_vm.subprocess.run") as command, patch.dict(os.environ,{},clear=True):
            with self.assertRaises(RuntimeError):lab.ensure_kvm()
            command.assert_not_called()

    def test_serial_operation_protocol(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        lab=Lab.__new__(Lab)
        lab.serial_ready=True
        lab.serial_socket=Mock()
        lab.serial=Mock()
        lab.serial.stat.return_value=SimpleNamespace(st_size=0)
        def reply(pattern,timeout,start):
            wire=lab.serial_socket.sendall.call_args.args[0].decode('ascii')
            prefix,token,op,phase=wire.strip().split()
            self.assertEqual((prefix,op,phase),('RC3REQ','apps','printing'))
            return f'RC3BEGIN {token}\nRC3_CUPS_LOCAL_ONLY_PASS\nRC3END {token} 0\n'
        lab.wait_serial=reply
        self.assertIn('RC3_CUPS_LOCAL_ONLY_PASS',lab.run_guest('apps','printing',marker='RC3_CUPS_LOCAL_ONLY_PASS'))
        for op,phase in (('bash -c rm',None),('apps','printing; touch /tmp/x'),('boot-id','unexpected')):
            with self.assertRaises(ValueError):lab.run_guest(op,phase)
        lab.wait_serial=lambda pattern,timeout,start:'RC3END '+lab.serial_socket.sendall.call_args.args[0].decode().split()[1]+' 0\n'
        with self.assertRaisesRegex(RuntimeError,'begin marker'):
            lab.run_guest('apps','printing')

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
