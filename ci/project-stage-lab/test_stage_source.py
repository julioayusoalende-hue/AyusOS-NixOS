import os
from pathlib import Path
import tempfile
import unittest
import shutil
import stat
import zipfile
import io
import subprocess
import sys
import json
from unittest.mock import patch
import project_migration as PM
import stable_files as F
import stage_source as S
import target as installer

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/"stable"
CANDIDATE=HERE.parent/"hplip-product-candidate"
def archive_of(installed):
    inv=F.snapshot(installed,os.geteuid())
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name,row in sorted(inv.items()):
            info=zipfile.ZipInfo(name+("/" if row[0]=="dir" else ""))
            info.create_system=3
            info.external_attr=(row[1]|(stat.S_IFDIR if row[0]=="dir" else stat.S_IFREG))<<16
            data=b"" if row[0]=="dir" else (installed/name).read_bytes()
            z.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED)
    return output.getvalue()

class ActualInstalledSource(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work=tempfile.TemporaryDirectory()
        cls.base=Path(cls.work.name)
        # Exact git source, not a local working tree with pycache.
        old=cls.base/"old";old.mkdir()
        a=subprocess.run(["git","archive","HEAD"],cwd=BASE,check=True,stdout=subprocess.PIPE).stdout
        subprocess.run(["tar","-xf","-","-C",old],input=a,check=True)
        assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=BASE,text=True).strip()=="6f2a192fd2db6d0c068ed436a4efcc6824efbfb9"
        # Candidate is copied from the verified exact five-file candidate
        # snapshot, preserving its leaf links, never including .git or cache.
        candidate=cls.base/"candidate"
        shutil.copytree(old,candidate,symlinks=True)
        for name in ("config/stable-source-paths.json","flake.nix","modules/peripherals.nix",
                     "packages/hplip-ipp-discovery.patch","packages/hplip.nix"):
            shutil.copy2(CANDIDATE/name,candidate/name)
        assert PM.sha((candidate/"packages/hplip-ipp-discovery.patch").read_bytes())=="bdac95683e87eac9caa882cba69cf47afae11d02197e1b11c9b4376f978ebf6d"
        # Actual installer normalizes aliases and modes.
        cls.old_installed=cls.base/"old-installed"
        cls.new_installed=cls.base/"new-installed"
        installer.copy_managed_payload(old,cls.old_installed)
        installer.copy_managed_payload(candidate,cls.new_installed)
        cls.archive=archive_of(cls.new_installed)
        new,files=PM.archive_inventory(cls.archive)
        old_inv=F.snapshot(cls.old_installed,os.geteuid())
        assert PM.catalogue(new,files)=="13e16daa13cc0a44eea9a8d4f940d30dded1bdab4becab1477de5ee8192e149e"
        cls.verification={"manifest":{"previousSourceSha256":PM.sha(PM.canonical(old_inv)),
                     "archiveBytes":len(cls.archive),"archiveSha256":PM.sha(cls.archive),
                     "targetSourceSha256":PM.sha(PM.canonical(new)),
                     "targetCatalogueSha256":PM.catalogue(new,files)}}
    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.source=self.root/"nixos"
        self.source.mkdir()
        shutil.copytree(self.old_installed,self.source/"ayusos")
        (self.source/"hardware-configuration.nix").write_text("# local hardware")
        (self.source/"hardware-configuration.nix").chmod(0o600)
        (self.source/"configuration.nix").write_text("# local stateVersion and users")
        (self.source/"flake.lock").write_text('{"local":"original outer pin"}')
        (self.source/"ayusos-profile.nix").write_text("# original desktop profile")
        (self.source/"local-alias.nix").symlink_to("configuration.nix")
        self.before=F.snapshot(self.source,os.geteuid())

    def stage(self):
        return S.create_stage(self.source,self.root,self.archive,self.verification,owner=os.geteuid())

    def test_exact_prior_and_candidate_installer_copy(self):
        stage,p=self.stage()
        self.assertEqual(F.snapshot(self.source,os.geteuid()),self.before)
        self.assertEqual((stage/"hardware-configuration.nix").stat().st_mode&0o777,0o600)
        self.assertEqual((stage/"local-alias.nix").readlink(),Path("configuration.nix"))
        self.assertEqual((stage/"ayusos/packages/hplip.nix").read_bytes(),(self.new_installed/"packages/hplip.nix").read_bytes())
        S.verify_stage(self.source,stage,p,owner=os.geteuid(),phase="before")

    def test_atomic_exchange_and_deliberate_restore(self):
        stage,p=self.stage()
        self.assertFalse((self.source/"ayusos/packages/hplip.nix").exists())
        S.exchange_stage(self.source,stage,p,owner=os.geteuid(),phase="before")
        self.assertTrue((self.source/"ayusos/packages/hplip.nix").exists())
        self.assertFalse((stage/"ayusos/packages/hplip.nix").exists())
        S.exchange_stage(self.source,stage,p,owner=os.geteuid(),phase="after")
        self.assertEqual(F.snapshot(self.source,os.geteuid()),self.before)

    def test_atomic_exchange_refuses_modified_before_switch(self):
        stage,p=self.stage()
        (self.source/"configuration.nix").write_text("modified")
        with self.assertRaisesRegex(ValueError,"snapshot mismatch"):
            S.exchange_stage(self.source,stage,p,owner=os.geteuid(),phase="before")
        self.assertFalse((self.source/"ayusos/packages/hplip.nix").exists())

    def test_reject_modified_local_payload(self):
        (self.source/"ayusos/config/kwinrc").write_text("custom")
        with self.assertRaisesRegex(ValueError,"old payload differs"):self.stage()
        self.assertFalse(list(self.root.glob(".ayusos-project-stage-*")))

    def test_stage_reject_modified_archive(self):
        self.archive=self.archive+b"x"
        with self.assertRaisesRegex(ValueError,"candidate differs"):self.stage()

    def test_outer_link_into_managed_payload(self):
        (self.source/"local-alias.nix").unlink()
        (self.source/"local-alias.nix").symlink_to("ayusos/modules/common.nix")
        with self.assertRaisesRegex(ValueError,"outer link"):self.stage()

    def test_source_edit_after_prepare_rejected(self):
        stage,p=self.stage()
        (self.source/"configuration.nix").write_text("changed")
        with self.assertRaisesRegex(ValueError,"snapshot mismatch"):
            S.verify_stage(self.source,stage,p,owner=os.geteuid(),phase="before")

    def test_candidate_edit_after_prepare_rejected(self):
        stage,p=self.stage()
        (stage/"hardware-configuration.nix").write_text("changed")
        with self.assertRaisesRegex(ValueError,"snapshot mismatch"):
            S.verify_stage(self.source,stage,p,owner=os.geteuid(),phase="before")

    def test_hardlink_rejected(self):
        os.link(self.source/"configuration.nix",self.source/"another.nix")
        with self.assertRaisesRegex(ValueError,"hard-linked"):self.stage()

    def test_xattr_rejected(self):
        os.setxattr(self.source/"configuration.nix","user.test",b"preserve")
        with self.assertRaisesRegex(ValueError,"extended attributes"):self.stage()

    def test_stage_outside_parent_rejected(self):
        with self.assertRaisesRegex(ValueError,"canonical sibling"):
            S.create_stage(self.source,self.root.parent,self.archive,self.verification,owner=os.geteuid())

if __name__=="__main__":unittest.main()
