"""LAB ONLY: bind authenticated public evidence to one native preparation.

The future immutable operator gathers preflight and staged-build data itself,
under the shared lock. Nothing in a plan alone authorizes execution.
"""
import re
import stable_policy as P
import stable_index as I
import update_system as U
import project_migration as PM
import public_bridge as B
import project_evidence as E
import effective_proof

FIELDS={"schema","kind","transactionId","machineSha256","identity","epoch",
        "projectSequence","acceptedAt","consent","oldBootId","oldClosure","newClosure",
        "priorGeneration","oldInventory","oldCatalogue","oldState","privateSnapshots",
        "artifactHashes","stageHolder","stageProof","effectiveProof","legacyPreparedSha256",
        "seedIndexSha256","seedAppliedSha256"}
def private_bytes(preflight):
    return {"index":preflight["indexRaw"],"edge":preflight["edgeRaw"],"applied":preflight["appliedRaw"]}

def verify(plan,artifacts,private,pem,*,machine_hash,local,now,min_index=1,min_edge=1,pin=PM.PIN):
    PM.check(isinstance(plan,dict) and set(plan)==FIELDS
             and type(plan["schema"]) is int and plan["schema"]==1
             and plan["kind"]=="project-plan-v1" and type(plan["epoch"]) is int and plan["epoch"]==1
             and plan["identity"]==local and plan["machineSha256"]==machine_hash and PM.digest(machine_hash)
             and plan["consent"] is True,"plan identity/consent")
    PM.check(isinstance(plan["transactionId"],str) and re.fullmatch(r"[a-f0-9]{32}",plan["transactionId"])
             and type(plan["projectSequence"]) is int and plan["projectSequence"]>0
             and type(now) is int and type(plan["acceptedAt"]) is int and 0<plan["acceptedAt"]<=now
             and isinstance(plan["oldBootId"],str) and U.BOOT_ID.fullmatch(plan["oldBootId"])
             and isinstance(plan["priorGeneration"],str) and re.fullmatch(r"[1-9][0-9]*",plan["priorGeneration"]),
             "plan identity/time/generation")
    for k in ("oldClosure","newClosure"):
        PM.check(isinstance(plan[k],str) and re.fullmatch(r"/nix/store/[0-9a-df-np-sv-z]{32}-[^/]+",plan[k]),"closure path")
    PM.check(plan["oldClosure"]!=plan["newClosure"],"closure did not change")
    PM.check(isinstance(plan["stageHolder"],str)
             and re.fullmatch(r"\.ayusos-project-stage-[a-z0-9_]{8}",plan["stageHolder"]),
             "noncanonical stage holder")
    stage=plan["stageProof"];effective=plan["effectiveProof"]
    PM.check(isinstance(stage,dict) and set(stage)=={"before","after","outer","rootMode"}
             and all(PM.digest(stage[k]) for k in ("before","after","outer"))
             and stage["before"]!=stage["after"] and type(stage["rootMode"]) is int
             and stage["rootMode"] in (0o700,0o750,0o755),"stage proof")
    PM.check(isinstance(effective,dict) and set(effective)=={"projectionSha256","effective"}
             and effective["projectionSha256"]==PM.sha(effective_proof.PROJECTION.encode())
             and isinstance(effective["effective"],dict) and set(effective["effective"])==effective_proof.FIELDS
             and all(PM.digest(v) for v in effective["effective"].values()),"effective proof")
    PM.check(plan["legacyPreparedSha256"] is None or PM.digest(plan["legacyPreparedSha256"]),"prepared proof")
    PM.check(set(artifacts)==E.ARTIFACTS and set(private)==E.PRIVATE
             and plan["artifactHashes"]=={k:PM.sha(v) for k,v in artifacts.items()}
             and plan["privateSnapshots"]=={k:E.nullable_hash(v) for k,v in private.items()},"plan evidence changed")
    verified=B.verify_public(artifacts["bridge.json"],artifacts["bridge.sig"],pem,
              migration_raw=artifacts["migration.json"],migration_sig=artifacts["migration.sig"],
              archive=artifacts["archive.zip"],old_index=artifacts["old-index.json"],
              old_signature=artifacts["old-index.sig"],new_index=artifacts["new-index.json"],
              new_signature=artifacts["new-index.sig"],local=local,old_inventory=plan["oldInventory"],
              old_catalogue=plan["oldCatalogue"],local_state=plan["oldState"],
              local_index_raw=private["index"],local_edge_raw=private["edge"],
              applied_raw=private["applied"],project_sequence=0,previous_epoch=0,
              now=plan["acceptedAt"],explicit_consent=True,pin=pin)
    old=P.load(artifacts["old-index.json"]);new=P.load(artifacts["new-index.json"])
    PM.check(type(min_index) is int and 1<=min_index<=old["sequence"]<new["sequence"]
             and type(min_edge) is int and 1<=min_edge<=U.MAX_SEQUENCE
             and (verified["newEpoch"]["edgeSequence"]==0 or verified["newEpoch"]["edgeSequence"]>=min_edge)
             and plan["projectSequence"]==verified["manifest"]["sequence"],"sequence floors")
    seed_index,seed_applied=E.seed(verified,artifacts,local,min_index)
    PM.check(plan["seedIndexSha256"]==PM.sha(seed_index)
             and plan["seedAppliedSha256"]==E.nullable_hash(seed_applied),"seed mismatch")
    return {"verified":verified,"seedIndex":seed_index,"seedApplied":seed_applied}

def receipt_from_confirmed(plan,*,boot_id,selected,booted,generation,when,confirmed):
    """Only deterministic encoding. Caller verifies actual closure, source,
    selected generation and affirmative consent, never reads them from input."""
    PM.check(confirmed is True and selected==booted==plan["newClosure"]
             and isinstance(boot_id,str) and U.BOOT_ID.fullmatch(boot_id) and boot_id!=plan["oldBootId"]
             and isinstance(generation,str) and re.fullmatch(r"[1-9][0-9]*",generation)
             and int(generation)>int(plan["priorGeneration"])
             and type(when) is int and when>=plan["acceptedAt"],"actual confirmation not established")
    r={k:plan[k] for k in E.FIELDS & FIELDS}
    r.update(schema=1,kind="project-commit-v1",confirmation=True,confirmedAt=when,
             newBootId=boot_id,confirmedGeneration=generation,
             stageBeforeSha256=plan["stageProof"]["before"],stageAfterSha256=plan["stageProof"]["after"],
             effectiveProofSha256=PM.sha(PM.canonical(plan["effectiveProof"])))
    PM.check(set(r)==E.FIELDS,"receipt encoding mismatch")
    return r
