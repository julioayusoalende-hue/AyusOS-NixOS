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
                    b'{"id":2,"return":{"status":"running"}}\n')
                self.sent=[]
            def settimeout(self,t): pass
            def connect(self,p): pass
            def makefile(self,m): return self.stream
            def sendall(self,data): self.sent.append(json.loads(data))
            def close(self): pass
        transport=FakeSocket()
        with patch("rc3_vm.socket.socket",return_value=transport):
            q=QMP('/synthetic-qmp')
            self.assertEqual(q.cmd('query-status'),{'status':'running'})
            self.assertEqual([x['execute'] for x in transport.sent],['qmp_capabilities','query-status'])
            self.assertEqual([x['id'] for x in transport.sent],[1,2])
            q.close()

if __name__=='__main__':unittest.main()
