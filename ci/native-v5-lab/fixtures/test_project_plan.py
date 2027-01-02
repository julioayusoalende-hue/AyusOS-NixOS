import copy
import unittest
import subprocess
import project_plan as A
import project_migration as PM
import project_evidence as E
import effective_proof as F
import test_project_evidence as R
from test_public_bridge import NOW

class Plan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):R.Receipt.setUpClass.__func__(cls)
    @classmethod
    def tearDownClass(cls):R.Receipt.tearDownClass.__func__(cls)
    def setUp(self):
        R.Receipt.setUp(self)
        self.plan={k:self.r[k] for k in A.FIELDS & E.FIELDS}
        self.plan.update(kind="project-plan-v1",stageHolder=".ayusos-project-stage-abcdefgh",
             stageProof={"before":"1"*64,"after":"2"*64,"outer":"3"*64,"rootMode":0o755},
             effectiveProof={"projectionSha256":PM.sha(F.PROJECTION.encode()),
                             "effective":{k:"4"*64 for k in F.FIELDS}},legacyPreparedSha256=None)
    def verify_plan(self,**kwargs):
        config=dict(machine_hash=self.machine,local=self.args["local"],now=NOW+20,pin=self.pin)
        config.update(kwargs)
        return A.verify(self.plan,self.artifacts,self.private,self.pem,**config)
    def confirm(self,**kwargs):
        args=dict(boot_id=self.r["newBootId"],selected=self.plan["newClosure"],
                  booted=self.plan["newClosure"],generation="2",when=NOW+30,confirmed=True)
        args.update(kwargs)
        return A.receipt_from_confirmed(self.plan,**args)
    def test_native_confirmation_encoding_roundtrip(self):
        self.verify_plan()
        receipt=self.confirm()
        result=E.verify_commit(PM.canonical(receipt),PM.canonical(self.marker),self.artifacts,self.private,self.pem,
            machine_hash=self.machine,local=self.args["local"],now=NOW+86400,pin=self.pin)
        self.assertEqual(result["receipt"],receipt)
    def test_requires_distinct_boot_and_profile(self):
        for args in ({"boot_id":self.plan["oldBootId"]},{"selected":self.plan["oldClosure"]},
                     {"booted":self.plan["oldClosure"]},{"generation":"1"},{"confirmed":False}):
            with self.assertRaises(ValueError):self.confirm(**args)
    def test_reject_paths(self):
        for bad in ("../escape",".ayusos-project-stage-abcdefgh/source","/etc/nixos"):
            self.plan["stageHolder"]=bad
            with self.assertRaisesRegex(ValueError,"stage holder"):self.verify_plan()
    def test_reject_machine_and_time(self):
        with self.assertRaises(ValueError):self.verify_plan(machine_hash="e"*64)
        with self.assertRaises(ValueError):self.verify_plan(now=NOW-1)
    def test_reject_noncanonical_effective_projection(self):
        self.plan["effectiveProof"]["projectionSha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"effective proof"):self.verify_plan()
    def test_reject_changed_seed_and_public_signature(self):
        expected=self.plan["seedIndexSha256"];self.plan["seedIndexSha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"seed mismatch"):self.verify_plan()
        self.plan["seedIndexSha256"]=expected
        self.artifacts["bridge.sig"]=b"x"*256
        self.plan["artifactHashes"]["bridge.sig"]=PM.sha(self.artifacts["bridge.sig"])
        with self.assertRaises(subprocess.CalledProcessError):self.verify_plan()
if __name__=="__main__":unittest.main()
