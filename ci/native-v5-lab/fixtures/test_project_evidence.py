import copy
import unittest
import subprocess
import project_migration as PM
import public_bridge as B
import project_evidence as E
from test_public_bridge import PublicBridgeTests as Fixture,NOW

class Receipt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):Fixture.setUpClass.__func__(cls)
    @classmethod
    def tearDownClass(cls):Fixture.tearDownClass.__func__(cls)
    def setUp(self):
        Fixture.setUp(self)
        self.bundle=Fixture.bundle.__get__(self)
        self.signed=Fixture.signed.__get__(self)
        self.manifest=Fixture.manifest.__get__(self)
        self.bridge,self.args,old,new=self.bundle()
        br,bs=self.signed(self.bridge)
        a=self.args
        self.artifacts={"bridge.json":br,"bridge.sig":bs,"migration.json":a["migration_raw"],"migration.sig":a["migration_sig"],
            "archive.zip":a["archive"],"old-index.json":a["old_index"],"old-index.sig":a["old_signature"],
            "new-index.json":a["new_index"],"new-index.sig":a["new_signature"]}
        self.private={"index":None,"edge":None,"applied":None}
        self.pin=PM.sha(self.pem);self.machine="a"*64
        verified=B.verify_public(br,bs,self.pem,**a)
        idx,app=E.seed(verified,self.artifacts,a["local"],1)
        self.r={"schema":1,"kind":"project-commit-v1","transactionId":"d"*32,"machineSha256":self.machine,
                "identity":a["local"],"epoch":1,"projectSequence":self.bridge["projectSequence"],
                "acceptedAt":NOW,"confirmedAt":NOW+30,"consent":True,"confirmation":True,
                "oldBootId":"10000000-1111-2222-3333-444444444444","newBootId":"20000000-1111-2222-3333-444444444444",
                "oldClosure":"/nix/store/"+"a"*32+"-old","newClosure":"/nix/store/"+"b"*32+"-new",
                "priorGeneration":"1","confirmedGeneration":"2","oldInventory":a["old_inventory"],
                "oldCatalogue":a["old_catalogue"],"oldState":a["local_state"],
                "privateSnapshots":{k:None for k in self.private},
                "artifactHashes":{k:PM.sha(v) for k,v in self.artifacts.items()},
                "seedIndexSha256":PM.sha(idx),"seedAppliedSha256":None,
                "stageBeforeSha256":"1"*64,"stageAfterSha256":"2"*64,"effectiveProofSha256":"3"*64}
        self.marker={"kind":"project","epoch":1,"bridgeSha256":PM.sha(br)}
    def verify(self,**kw):
        args=dict(machine_hash=self.machine,local=self.args["local"],now=NOW+86400,pin=self.pin)
        args.update(kw)
        return E.verify_commit(PM.canonical(self.r),PM.canonical(self.marker),self.artifacts,self.private,self.pem,**args)
    def test_exact_signed_history_after_expiry(self):
        result=self.verify()
        self.assertEqual(result["receipt"],self.r)
        self.assertEqual(result["verified"]["newEpoch"]["indexSequence"],13)
        self.assertIsNone(result["seedApplied"])
    def test_no_consent_or_wrong_machine(self):
        self.r["consent"]=False
        with self.assertRaises(ValueError):self.verify()
        self.r["consent"]=True
        with self.assertRaises(ValueError):self.verify(machine_hash="b"*64)
    def test_wrong_boot_or_clock(self):
        self.r["newBootId"]=self.r["oldBootId"]
        with self.assertRaises(ValueError):self.verify()
        self.r["newBootId"]="20000000-1111-2222-3333-444444444444"
        with self.assertRaises(ValueError):self.verify(now=NOW+10)
    def test_changed_artifact_even_with_recomputed_hash(self):
        self.artifacts["new-index.sig"]=b"x"*256
        self.r["artifactHashes"]["new-index.sig"]=PM.sha(self.artifacts["new-index.sig"])
        with self.assertRaises(subprocess.CalledProcessError):self.verify()
    def test_changed_marker(self):
        self.marker["epoch"]=True
        with self.assertRaisesRegex(ValueError,"marker"):self.verify()
    def test_seed_or_state_changed(self):
        self.r["seedIndexSha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"seed"):self.verify()
    def test_missing_private_record_distinct_empty(self):
        self.private["index"]=b""
        self.r["privateSnapshots"]["index"]=PM.sha(b"")
        with self.assertRaises(ValueError):self.verify()
    def test_wrong_immutable_key(self):
        with self.assertRaises(ValueError):self.verify(pin=PM.PIN)
if __name__=="__main__":unittest.main()
