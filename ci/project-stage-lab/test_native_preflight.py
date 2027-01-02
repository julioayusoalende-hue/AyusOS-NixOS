import os
from pathlib import Path
import tempfile
import unittest
import json
import shutil
import stable_update as T
import stable_files as F
import update_system as U
import native_preflight as N
import project_migration as PM
import target as installer
import subprocess

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/"stable"
class Preflight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.payload=Path(cls.temp.name)/"git"
        cls.payload.mkdir()
        a=subprocess.check_output(["git","archive","HEAD"],cwd=BASE)
        subprocess.run(["tar","-xf","-","-C",cls.payload],input=a,check=True)
    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.source=self.root/"nixos";self.source.mkdir()
        installer.copy_managed_payload(self.payload,self.source/"ayusos")
        (self.source/"flake.lock").write_bytes((self.payload/"flake.lock").read_bytes())
        (self.source/"configuration.nix").write_text("# local config")
        self.state=self.root/"state";self.state.mkdir()
        self.gc=self.root/"gc";self.gc.mkdir()
        self.profile=self.root/"system"
        self.booted=self.root/"booted"
        self.bootid=self.root/"bootid";self.bootid.write_text("20000000-1111-2222-3333-444444444444")
        self.old=self.root/"old";etc=self.old/"etc/ayusos";etc.mkdir(parents=True)
        self.new=self.root/"new"
        self.local=json.loads((self.payload/"config/release-identity.json").read_bytes())
        self.cfg=(self.payload/"config/stable-channel.json").read_bytes()
        self.key=self.payload/"config/stable-public.pem"
        (etc/"release-identity.json").write_bytes(F.canonical(self.local))
        (etc/"stable-channel.json").write_bytes(self.cfg)
        (etc/"stable-update-public.pem").write_bytes(self.key.read_bytes())
        (self.old/"etc/os-release").write_text("VERSION_ID=26.11\nAYUSOS_RELEASE=1.0-STABLE\n")
        names=json.loads((self.payload/"config/stable-source-paths.json").read_bytes())
        current={name:F.sha((self.source/F.PREFIX/name).read_bytes()) for name in names}
        (self.old/"etc"/F.CATALOG).write_bytes(F.canonical(current))
        (self.old/"bin").mkdir();p=self.old/"bin/switch-to-configuration";p.write_text("#!/bin/sh\nexit 0\n");p.chmod(0o755)
        (self.root/"system-1-link").symlink_to(self.old)
        self.profile.symlink_to("system-1-link");self.booted.symlink_to(self.old)
        self.tx=T.StableTransaction(self.source,self.state,self.profile,self.booted,self.bootid,
            self.local,gcroots=self.gc,fixture_root=self.root)

    def check(self):return N.local_preflight(self.tx,self.key,self.cfg,require_power=lambda:None)

    def test_exact_frozen_initial(self):
        first=self.check()
        self.assertEqual(first["catalogue"],"1d2d69720ab5d76101be9349702b65beda99fea029789ca5a3d73e7e4c145461")
        self.assertIsNone(first["appliedRaw"])
        self.assertEqual(first["old"],str(self.old))
        self.assertEqual(first["generation"],"1")
        self.assertEqual(N.recheck_same(self.tx,self.key,self.cfg,first,require_power=lambda:None),first)
        self.assertEqual(list(self.state.iterdir()),[])

    def test_legacy_confirmed_prepared_preserved(self):
        U.atomic(self.tx.sequence,b"1")
        U.atomic(self.tx.prepared,F.canonical(dict(channel="STABLE",sequence=1,target=str(self.old),
           preparedAt=1798870000,preparedBootId="10000000-1111-2222-3333-444444444444")))
        self.assertEqual(self.check()["appliedRaw"],b"1") # signed edge checked later by V3
        self.assertTrue(self.tx.prepared.exists())

    def test_legacy_unconfirmed_prepared_rejected(self):
        U.atomic(self.tx.sequence,b"1")
        U.atomic(self.tx.prepared,F.canonical(dict(channel="STABLE",sequence=1,target=str(self.old),
           preparedAt=1798870000,preparedBootId=self.bootid.read_text())))
        with self.assertRaisesRegex(ValueError,"pending or mismatched"):self.check()

    def test_legacy_hold_rejected(self):
        U.atomic(self.tx.hold,b'{"kind":"project"}')
        with self.assertRaises(ValueError):self.check()
        self.assertTrue(self.tx.hold.exists())

    def test_legacy_journal_rejected(self):
        U.atomic(self.tx.journal,b'{}')
        with self.assertRaisesRegex(ValueError,"legacy transaction pending"):self.check()

    def test_unrelated_selected_profile_rejected(self):
        self.profile.unlink();self.profile.symlink_to(self.root/"missing")
        with self.assertRaisesRegex(ValueError,"selected boot differs"):self.check()

    def test_changed_outer_source_after_preflight(self):
        before=self.check()
        (self.source/"configuration.nix").write_text("changed")
        with self.assertRaisesRegex(ValueError,"legacy preflight changed"):
            N.recheck_same(self.tx,self.key,self.cfg,before,require_power=lambda:None)

    def test_old_channel_in_closure_tamper(self):
        c=json.loads(self.cfg);c["autoApply"]=not c["autoApply"]
        (self.old/"etc/ayusos/stable-channel.json").write_bytes(F.canonical(c))
        with self.assertRaisesRegex(ValueError,"old generation channel changed"):self.check()

    def test_new_closure_identity_catalogue_channel(self):
        shutil.copytree(self.old,self.new)
        m={"targetCatalogueSha256":self.check()["catalogue"]}
        self.assertTrue(N.verify_new_closure(self.tx,self.new,self.key,self.cfg,m))
        (self.new/"etc/ayusos/stable-update-public.pem").write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError,"new generation key changed"):
            N.verify_new_closure(self.tx,self.new,self.key,self.cfg,m)

if __name__=="__main__":unittest.main()
