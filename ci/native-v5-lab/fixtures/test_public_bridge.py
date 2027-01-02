import copy
import subprocess
import unittest
from pathlib import Path
import tempfile

import project_migration as PM
import public_bridge as B
import stable_index as I
from test_project_migration import Tests as Fixture, NOW

class PublicBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Fixture.setUpClass.__func__(cls)
    @classmethod
    def tearDownClass(cls):
        Fixture.tearDownClass.__func__(cls)
    setUp=Fixture.setUp
    signed=Fixture.signed
    manifest=Fixture.manifest

    def bundle(self):
        oldstate={"nixpkgsSha256":"1"*64,"managedSha256":"2"*64,"sourceSha256":self.old_cat}
        local={"product":"AyusOS-NixOS","id":"1.0-STABLE","kind":"stable","nixosRelease":"26.11","updateChannel":"STABLE"}
        def genesis(state,sequence):
            return dict(schemaVersion=4,product="AyusOS-NixOS",channel="STABLE",productRelease="1.0-STABLE",
                        sequence=sequence,issuedAt=NOW-30,expiresAt=NOW+600,base=state,head=state,
                        baseSequence=0,headSequence=0,edges=[],major=None)
        old=genesis(oldstate,12);oraw,osig=self.signed(old)
        self.watermarks={"project":0,"edge":{"sequence":0,"sha256":B.GENESIS_EDGE},
                         "index":{"sequence":12,"sha256":PM.sha(oraw)}}
        manifest,archive=self.manifest();mraw,msig=self.signed(manifest)
        newstate={**oldstate,"sourceSha256":manifest["targetCatalogueSha256"]}
        new=genesis(newstate,13);nraw,nsig=self.signed(new)
        bridge=dict(schemaVersion=3,kind="project-public-epoch-v3",product="AyusOS-NixOS",productRelease="1.0-STABLE",
                    channel="STABLE",migrationSha256=PM.sha(mraw),projectSequence=manifest["sequence"],fromEpoch=0,toEpoch=1,
                    oldIndexSha256=PM.sha(oraw),newIndexSha256=PM.sha(nraw),appliedSequence=0,oldState=oldstate,newState=newstate,
                    issuedAt=NOW-1,expiresAt=NOW+6)
        args=dict(migration_raw=mraw,migration_sig=msig,archive=archive,old_index=oraw,old_signature=osig,
                  new_index=nraw,new_signature=nsig,local=local,old_inventory=self.old_inv,old_catalogue=self.old_cat,
                  local_state=oldstate,local_index_raw=None,local_edge_raw=None,applied_raw=None,
                  project_sequence=0,previous_epoch=0,now=NOW,explicit_consent=True,pin=PM.sha(self.pem))
        return bridge,args,old,new

    def verify(self,b,args):
        raw,sig=self.signed(b);return B.verify_public(raw,sig,self.pem,**args)

    def test_exact_shared_bundle_different_device_times_and_never_checked(self):
        b,a,old,_=self.bundle()
        fresh=self.verify(b,a)
        outcomes=[]
        for observed in (NOW-20,NOW-10,NOW-1):
            private=I.watermark(old,a["old_index"],None,a["local"],1,observed)
            outcomes.append(self.verify(b,dict(a,local_index_raw=PM.canonical(private))))
        self.assertTrue(all(o["newEpoch"]==fresh["newEpoch"] for o in outcomes))
        self.assertEqual(len({o["privateSnapshots"]["index"] for o in outcomes}),3)
        self.assertIsNone(fresh["privateSnapshots"]["index"])

    def test_older_valid_observation_continuity(self):
        b,a,old,_=self.bundle()
        prior=dict(old,sequence=11);pr,_=self.signed(prior)
        record=I.watermark(prior,pr,None,a["local"],1,NOW-10)
        result=self.verify(b,dict(a,local_index_raw=PM.canonical(record)))
        self.assertEqual(result["oldObservation"]["sequence"],12)

    def test_newer_local_index_cannot_regress(self):
        b,a,old,_=self.bundle()
        future=dict(old,sequence=13);fr,_=self.signed(future)
        record=I.watermark(future,fr,None,a["local"],1,NOW-1)
        with self.assertRaises(ValueError):self.verify(b,dict(a,local_index_raw=PM.canonical(record)))

    def test_same_sequence_different_hash(self):
        b,a,old,_=self.bundle()
        record=I.watermark(old,a["old_index"],None,a["local"],1,NOW-1);record["sha256"]="f"*64
        with self.assertRaises(ValueError):self.verify(b,dict(a,local_index_raw=PM.canonical(record)))

    def test_local_clock_ahead(self):
        b,a,old,_=self.bundle()
        record=I.watermark(old,a["old_index"],None,a["local"],1,NOW+1)
        with self.assertRaises(ValueError):self.verify(b,dict(a,local_index_raw=PM.canonical(record)))

    def test_never_checked_but_nonzero_applied_reject(self):
        b,a,_,_=self.bundle()
        with self.assertRaisesRegex(ValueError,"head not installed"):self.verify(b,dict(a,applied_raw=b"1"))

    def test_genesis_does_not_allow_edge_record_or_empty_file(self):
        b,a,_,_=self.bundle()
        for overrides in ({"local_edge_raw":b"{}"},{"applied_raw":b""},{"local_index_raw":b""}):
            with self.assertRaises(ValueError):self.verify(b,dict(a,**overrides))

    def test_no_consent_or_replayed_epoch(self):
        b,a,_,_=self.bundle()
        for overrides in ({"explicit_consent":False},{"previous_epoch":1},{"project_sequence":2}):
            with self.assertRaises(ValueError):self.verify(b,dict(a,**overrides))

    def test_source_mismatch_for_other_machine(self):
        b,a,_,_=self.bundle()
        with self.assertRaises(ValueError):self.verify(b,dict(a,local_state={**a["local_state"],"sourceSha256":"f"*64}))

    def test_index_signature_and_content_not_substitutable(self):
        b,a,_,new=self.bundle()
        with self.assertRaises(subprocess.CalledProcessError):self.verify(b,dict(a,new_signature=b"x"*256))
        new["sequence"]=14;nraw,nsig=self.signed(new)
        with self.assertRaisesRegex(ValueError,"byte binding"):self.verify(b,dict(a,new_index=nraw,new_signature=nsig))

    def test_new_epoch_sequence_must_increase_even_if_signed(self):
        b,a,_,new=self.bundle()
        new["sequence"]=12;nraw,nsig=self.signed(new);b["newIndexSha256"]=PM.sha(nraw)
        with self.assertRaisesRegex(ValueError,"genesis incompatible"):self.verify(b,dict(a,new_index=nraw,new_signature=nsig))

    def test_legacy_index_full_chain_verifier_rejects_bad_head(self):
        b,a,old,_=self.bundle()
        old["headSequence"]=1
        oraw,osig=self.signed(old);b["oldIndexSha256"]=PM.sha(oraw)
        with self.assertRaisesRegex(ValueError,"historial"):self.verify(b,dict(a,old_index=oraw,old_signature=osig))


    def edge_bundle(self):
        import base64
        import stable_policy as P
        import stable_files as F
        local={"product":"AyusOS-NixOS","id":"1.0-STABLE","kind":"stable","nixosRelease":"26.11","updateChannel":"STABLE"}
        pin=lambda rev,mod:dict(type="github",owner="NixOS",repo="nixpkgs",rev=rev*40,
                                narHash="sha256-"+"A"*43+"=",lastModified=mod)
        managed=PM.sha(b"[]\n")
        edge=dict(schemaVersion=P.SCHEMA,product="AyusOS-NixOS",productRelease="1.0-STABLE",
                  channel="STABLE",approved=True,commit="c"*40,sequence=8,issuedAt=NOW-3600,
                  expiresAt=NOW-1800,transition=dict(kind="maintenance",fromNixos="26.11",toNixos="26.11"),
                  previous=pin("a",1),nixpkgs=pin("b",2),
                  managed=dict(packages=[],previousSha256=managed,sha256=managed),
                  source=dict(previousSha256=self.old_cat,sha256=self.old_cat,files=[]))
        candidate=F.sha(F.canonical({k:edge[k] for k in ("productRelease","commit","previous","nixpkgs","managed","source")}))
        edge["validation"]={d:dict(candidateSha256=candidate,tests={name:dict(candidateSha256=candidate,evidence="e"*64,**{"pass":True}) for name in P.ROUTINE_TESTS}) for d in ("kde","xfce")}
        eraw,esig=self.signed(edge)
        before,oldstate=I.edge_states(edge)
        wrap=dict(approvedAt=NOW-2000,manifest=base64.b64encode(eraw).decode(),signature=base64.b64encode(esig).decode())
        old=dict(schemaVersion=4,product="AyusOS-NixOS",productRelease="1.0-STABLE",channel="STABLE",
                 sequence=20,issuedAt=NOW-30,expiresAt=NOW+600,base=before,head=oldstate,baseSequence=0,
                 headSequence=8,edges=[wrap],major=None)
        oraw,osig=self.signed(old)
        self.watermarks={"project":0,"edge":{"sequence":8,"sha256":PM.sha(eraw)},"index":{"sequence":20,"sha256":PM.sha(oraw)}}
        manifest,archive=self.manifest();mraw,msig=self.signed(manifest)
        newstate={**oldstate,"sourceSha256":manifest["targetCatalogueSha256"]}
        new=dict(old,sequence=21,base=newstate,head=newstate,baseSequence=8,headSequence=8,edges=[])
        nraw,nsig=self.signed(new)
        bridge=dict(schemaVersion=3,kind="project-public-epoch-v3",product="AyusOS-NixOS",productRelease="1.0-STABLE",
                    channel="STABLE",migrationSha256=PM.sha(mraw),projectSequence=manifest["sequence"],fromEpoch=0,toEpoch=1,
                    oldIndexSha256=PM.sha(oraw),newIndexSha256=PM.sha(nraw),appliedSequence=8,oldState=oldstate,newState=newstate,
                    issuedAt=NOW-1,expiresAt=NOW+6)
        args=dict(migration_raw=mraw,migration_sig=msig,archive=archive,old_index=oraw,old_signature=osig,
                  new_index=nraw,new_signature=nsig,local=local,old_inventory=self.old_inv,old_catalogue=self.old_cat,
                  local_state=oldstate,local_index_raw=None,local_edge_raw=None,applied_raw=b"8",
                  project_sequence=0,previous_epoch=0,now=NOW,explicit_consent=True,pin=PM.sha(self.pem))
        def local_records(observed):
            mark=dict(productRelease=local["id"],channel="STABLE",sequence=8,sha256=PM.sha(eraw),observedAt=observed)
            index=I.watermark(old,oraw,None,local,1,observed,applied=8)
            return dict(local_edge_raw=PM.canonical(mark),local_index_raw=PM.canonical(index))
        return bridge,args,local_records

    def test_same_public_migration_after_real_historical_signed_edge(self):
        b,a,records=self.edge_bundle()
        first=self.verify(b,dict(a,**records(NOW-20)))
        second=self.verify(b,dict(a,**records(NOW-1)))
        self.assertEqual(first["newEpoch"],second["newEpoch"])
        self.assertNotEqual(first["privateSnapshots"],second["privateSnapshots"])
        self.assertEqual(first["newEpoch"]["edgeSequence"],8)

    def test_historical_edge_missing_or_mismatched_private_watermark(self):
        b,a,records=self.edge_bundle()
        row=records(NOW-10)
        before=PM.load(row["local_edge_raw"]);before["sha256"]="f"*64
        bad=dict(row,local_edge_raw=PM.canonical(before))
        for overrides in (bad,dict(row,local_edge_raw=None),dict(row,local_index_raw=None)):
            with self.assertRaises(ValueError):self.verify(b,dict(a,**overrides))

    def test_applied_sequence_rollback_and_unconfirmed_forward_reject(self):
        b,a,records=self.edge_bundle();a.update(records(NOW-10))
        for applied in (None,b"7",b"9"):
            with self.assertRaises(ValueError):self.verify(b,dict(a,applied_raw=applied))


if __name__=="__main__":unittest.main()
