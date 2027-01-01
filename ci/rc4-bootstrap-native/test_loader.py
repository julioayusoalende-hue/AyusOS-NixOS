import io,pathlib,tempfile,subprocess,tarfile,unittest
import verify_extract as V
class Loader(unittest.TestCase):
 def setUp(self):
    t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.p=pathlib.Path(t.name)
    self.k=self.p/'key';self.pub=self.p/'pub';self.sig=self.p/'sig';self.arc=self.p/'archive'
    subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072','-out',self.k],check=True,capture_output=True)
    subprocess.run(['openssl','pkey','-in',self.k,'-pubout','-out',self.pub],check=True,capture_output=True)
    self.arc.write_bytes(pathlib.Path('rc4-testing-bootstrap.tar.gz').read_bytes());self.sign()
 def sign(self):
    subprocess.run(['openssl','dgst','-sha256','-sign',self.k,'-out',self.sig,self.arc],check=True)
 def run_loader(self,expected=None):
    return V.verify_extract(self.arc,self.sig,self.pub,self.p/'out',expected_archive=expected or V.sha(self.arc.read_bytes()),expected_key=V.sha(self.pub.read_bytes()))
 def test_valid(self):
    out=self.run_loader();self.assertEqual({p.name for p in out.iterdir()},V.NAMES)
 def test_tampered(self):
    self.arc.write_bytes(self.arc.read_bytes()+b'x')
    with self.assertRaises(subprocess.CalledProcessError):self.run_loader()
    self.assertFalse((self.p/'out').exists())
 def test_wrong_hash(self):
    with self.assertRaises(ValueError):self.run_loader('0'*64)
 def test_malicious_signed_archive(self):
    f=io.BytesIO()
    with tarfile.open(fileobj=f,mode='w:gz') as tar:
        i=tarfile.TarInfo('../evil');i.size=3;tar.addfile(i,io.BytesIO(b'bad'))
    self.arc.write_bytes(f.getvalue());self.sign()
    with self.assertRaises(ValueError):self.run_loader()
    self.assertFalse((self.p/'out').exists())
if __name__=='__main__':unittest.main(verbosity=2)
