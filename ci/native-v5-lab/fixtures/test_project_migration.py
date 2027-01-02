import copy
import io
import json
import stat
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
import project_migration as P

NOW=1700000000
def archive(files, *, mode=None):
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as z:
        dirs=set()
        for name in files:
            parts=name.split("/")
            dirs.update("/".join(parts[:n]) for n in range(1,len(parts)))
        for name in sorted(dirs):
            i=zipfile.ZipInfo(name+"/");i.create_system=3;i.external_attr=(stat.S_IFDIR|0o755)<<16
            z.writestr(i,b"")
        for name,data in sorted(files.items()):
            i=zipfile.ZipInfo(name);i.create_system=3;i.external_attr=(mode if name=="scripts/update.py" and mode is not None else stat.S_IFREG|0o644)<<16
            z.writestr(i,data)
    return out.getvalue()

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.key=Path(cls.tmp.name)/"key";pub=Path(cls.tmp.name)/"pub"
        subprocess.run(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048","-out",cls.key],capture_output=True,check=True)
        subprocess.run(["openssl","pkey","-in",cls.key,"-pubout","-out",pub],check=True)
        cls.pem=pub.read_bytes()
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        self.old={name:b"unchanged" for name in P.PROTECTED}
        self.old.update({"scripts/update.py":b"old code","scripts/control.py":b"old center",
            "config/stable-source-paths.json":P.canonical(["scripts/control.py","scripts/update.py"])})
        self.new={**self.old,"scripts/update.py":b"new reviewed code","scripts/control.py":b"new reviewed control centre"}
        self.old_inv,old_payload=P.archive_inventory(archive(self.old));self.old_cat=P.catalogue(self.old_inv,old_payload)
        self.local={"productRelease":"1.0-STABLE","nixosRelease":"26.11","protocol":4}
        self.watermarks={"project":1,"edge":{"sequence":8,"sha256":"8"*64},"index":{"sequence":12,"sha256":"c"*64}}
    def signed(self,m):
        raw=P.canonical(m)
        sig=subprocess.run(["openssl","dgst","-sha256","-sign",self.key],input=raw,capture_output=True,check=True).stdout
        return raw,sig
    def manifest(self,files=None):
        blob=archive(self.new if files is None else files)
        inv,payload=P.archive_inventory(blob)
        m=dict(schemaVersion=1,kind="project-migration-v1",product="AyusOS-NixOS",channel="STABLE",approved=True,
               productRelease="1.0-STABLE",nixosRelease="26.11",sequence=2,issuedAt=NOW-1,expiresAt=NOW+6,
               commit="1"*40,previousSourceSha256=P.sha(P.canonical(self.old_inv)),targetSourceSha256=P.sha(P.canonical(inv)),
               previousCatalogueSha256=self.old_cat,targetCatalogueSha256=P.catalogue(inv,payload),
               archiveSha256=P.sha(blob),archiveBytes=len(blob),protocolFrom=4,protocolTo=4,edgeWatermark=self.watermarks["edge"],indexWatermark=self.watermarks["index"])
        candidate=P.sha(P.canonical(m))
        m["validation"]={desktop:{gate:dict(candidateSha256=candidate,evidence="a"*64,**{"pass":True}) for gate in P.GATES} for desktop in ("kde","xfce")}
        return m,blob
    def verify(self,m,blob,**kwargs):
        raw,sig=self.signed(m)
        args=dict(local=self.local,old_inventory=self.old_inv,old_catalogue=self.old_cat,watermarks=self.watermarks,now=NOW,explicit_consent=True,expected_pin=P.sha(self.pem))
        args.update(kwargs)
        return P.verify(raw,sig,self.pem,blob,**args)
    def test_signed_full_update(self):
        m,blob=self.manifest();actual,inv=self.verify(m,blob)
        self.assertEqual(actual,m);self.assertEqual(inv["scripts/update.py"][2],P.sha(self.new["scripts/update.py"]))
    def test_no_consent(self):
        m,b=self.manifest()
        with self.assertRaisesRegex(ValueError,"consent"):self.verify(m,b,explicit_consent=False)
    def test_pin(self):
        m,b=self.manifest()
        with self.assertRaisesRegex(ValueError,"key pin"):self.verify(m,b,expected_pin=P.PIN)
    def test_trailing_signature(self):
        m,b=self.manifest();raw,sig=self.signed(m)
        with self.assertRaisesRegex(ValueError,"signature modulus"):
            P.verify_signature(raw,sig+b"x",self.pem,expected_pin=P.sha(self.pem))
    def test_tampered_signature(self):
        m,b=self.manifest();raw,sig=self.signed(m)
        with self.assertRaises(subprocess.CalledProcessError):
            P.verify_signature(raw+b"x",sig,self.pem,expected_pin=P.sha(self.pem))
    def test_archive_tamper(self):
        m,b=self.manifest()
        with self.assertRaisesRegex(ValueError,"archive binding"):self.verify(m,b+b"x")
    def test_expired(self):
        m,b=self.manifest()
        with self.assertRaisesRegex(ValueError,"freshness"):self.verify(m,b,now=NOW+6)
    def test_replay(self):
        m,b=self.manifest()
        with self.assertRaisesRegex(ValueError,"watermark"):self.verify(m,b,watermarks={**self.watermarks,"project":2})
    def test_wrong_watermarks(self):
        m,b=self.manifest()
        with self.assertRaisesRegex(ValueError,"watermark"):self.verify(m,b,watermarks={**self.watermarks,"edge":{"sequence":9,"sha256":"9"*64}})
    def test_same_watermark_sequence_wrong_digest(self):
        m,b=self.manifest()
        with self.assertRaisesRegex(ValueError,"watermark"):
            self.verify(m,b,watermarks={**self.watermarks,"edge":{"sequence":8,"sha256":"0"*64}})
    def test_custom_source(self):
        m,b=self.manifest(); inv=copy.deepcopy(self.old_inv);inv["scripts/control.py"][2]="0"*64
        with self.assertRaisesRegex(ValueError,"local source"):self.verify(m,b,old_inventory=inv)
    def test_wrong_catalogue(self):
        m,b=self.manifest()
        with self.assertRaisesRegex(ValueError,"local source"):self.verify(m,b,old_catalogue="0"*64)
    def test_protected(self):
        for name in sorted(P.PROTECTED):
            m,b=self.manifest({**self.new,name:b"tampered"})
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,"protected"):
                self.verify(m,b)
    def test_missing_evidence(self):
        m,b=self.manifest();del m["validation"]["kde"]["old-profile-recovery"]
        with self.assertRaisesRegex(ValueError,"required gates"):self.verify(m,b)
    def test_wrong_candidate(self):
        m,b=self.manifest();m["validation"]["xfce"]["effective-trust"]["candidateSha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"gate evidence"):self.verify(m,b)
    def test_traversal(self):
        for name in ("../escape","scripts/../escape","/absolute","../../etc/passwd"):
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,"archive name"):
                P.archive_inventory(archive({name:b"x"}))
    def test_special_modes(self):
        for mode in (stat.S_IFLNK|0o777,stat.S_IFIFO|0o644,stat.S_IFREG|0o777,stat.S_IFREG|0o4644):
            with self.subTest(mode=mode),self.assertRaisesRegex(ValueError,"nonregular"):
                P.archive_inventory(archive(self.new,mode=mode))
    def test_hardware(self):
        with self.assertRaisesRegex(ValueError,"archive name"):
            P.archive_inventory(archive({**self.new,"hardware-configuration.nix":b"changed"}))
    def test_wrong_channel(self):
        m,b=self.manifest();m["channel"]="TESTING"
        with self.assertRaisesRegex(ValueError,"identity"):self.verify(m,b)
    def test_wrong_protocol(self):
        m,b=self.manifest();m["protocolTo"]=5
        with self.assertRaisesRegex(ValueError,"protocol"):self.verify(m,b)

if __name__=="__main__":unittest.main()
