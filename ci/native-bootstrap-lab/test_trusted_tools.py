import unittest
import subprocess
import tempfile
from pathlib import Path
import hashlib
import shutil
import trusted_tools as T
class Wrapper(unittest.TestCase):
 def setUp(self):
    self.py='/nix/store/'+'0'*32+'-python3-3.13.11/bin'
    self.o='/nix/store/'+'1'*32+'-openssl-3.6.1-bin/bin'
    self.base=f'''#!/nix/store/{'2'*32}-bash/bin/bash\nset -o errexit\nexport PATH="{self.py}:{self.o}:$PATH"\nexec {self.py}/python3 -I -B -c 'import sys,runpy;runpy.run_module("stable_update",run_name="__main__")' "$@"\n'''
 def test_no_inherited_path(self):self.assertEqual(T.parse_wrapper(self.base.encode()),(self.py+'/python3',[self.py,self.o]))
 def test_reject_arbitrary_prefix(self):
    for bad in ('/tmp/bin:','/usr/bin:','$(foo):','$HOME:'):
        with self.assertRaises(ValueError):T.parse_wrapper(self.base.replace('export PATH="','export PATH="'+bad).encode())
 def test_reject_changed_exec(self):
    with self.assertRaises(ValueError):T.parse_wrapper(self.base.replace(' -I -B ',' ').encode())
 def test_reject_python_outside_path(self):
    with self.assertRaises(ValueError):T.parse_wrapper(self.base.replace(self.py+':','').encode())
class SignedCopy(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
    cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name);cls.openssl=shutil.which('openssl');cls.key=cls.root/'key'
    subprocess.run([cls.openssl,'genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072','-out',str(cls.key)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    cls.pem=subprocess.check_output([cls.openssl,'pkey','-in',str(cls.key),'-pubout']);cls.pin=hashlib.sha256(cls.pem).hexdigest()
    cls.code=cls.root/'code';cls.code.write_bytes(b'print("LAB ONLY")\n');cls.sig=cls.root/'signature';cls.sig.write_bytes(subprocess.check_output([cls.openssl,'dgst','-sha256','-sign',str(cls.key),str(cls.code)]))
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def run_copy(self,code=None,sig=None,pin=None):
    with tempfile.TemporaryDirectory() as work:
        result=T.authenticate_copy(code or self.code,sig or self.sig,self.pem,self.openssl,work,expected_pin=pin or self.pin)
        self.assertEqual(result.read_bytes(),self.code.read_bytes());self.assertEqual(result.stat().st_mode&0o777,0o600)
 def test_valid_real_signature(self):self.run_copy()
 def test_tamper(self):
    bad=self.root/'tampered';bad.write_bytes(self.code.read_bytes()+b'evil')
    with self.assertRaises(subprocess.CalledProcessError):self.run_copy(code=bad)
 def test_wrong_pin(self):
    with self.assertRaisesRegex(ValueError,'pinned PEM'):self.run_copy(pin='0'*64)
 def test_refuse_symlink(self):
    link=self.root/'link';link.symlink_to(self.code)
    with self.assertRaises(OSError):self.run_copy(code=link)
 def test_reject_signature_trailing_bytes(self):
    bad=self.root/'oversize-sig';bad.write_bytes(self.sig.read_bytes()+b'x')
    with self.assertRaises(ValueError):self.run_copy(sig=bad)
if __name__=='__main__':unittest.main()
