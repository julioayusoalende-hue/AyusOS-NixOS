"""LAB ONLY: signed bridge reauthentication and local evidence binding.

Trusted-root threat model (same as the frozen updater). Cryptography proves
publisher authority, not a local event. A separately immutable operator under
the maintenance lock attests actual confirmation by writing a root-owned
receipt; a malicious root can change the OS itself and is outside this model.
No TPM assumption and no claim of resistance to full root snapshot rollback.
This verifier is not the final runtime guard: later signed history, live
closure and journal phases must also be verified.
"""
import base64
import re
import stable_index as I
import stable_policy as P
import update_system as U
import project_migration as PM
import public_bridge as B

ARTIFACTS={"bridge.json","bridge.sig","migration.json","migration.sig","archive.zip",
           "old-index.json","old-index.sig","new-index.json","new-index.sig"}
PRIVATE={"index","edge","applied"}
FIELDS={"schema","kind","transactionId","machineSha256","identity","epoch","projectSequence",
        "acceptedAt","confirmedAt","consent","confirmation","oldBootId","newBootId","oldClosure",
        "newClosure","priorGeneration","confirmedGeneration","oldInventory","oldCatalogue","oldState",
        "privateSnapshots","artifactHashes","seedIndexSha256","seedAppliedSha256",
        "stageBeforeSha256","stageAfterSha256","effectiveProofSha256"}
def digest(x):
    return isinstance(x,str) and bool(re.fullmatch(r"[a-f0-9]{64}",x))
def nullable_hash(value):return None if value is None else PM.sha(value)
def seed(verified, artifacts, local, minimum):
    m=verified["newEpoch"];b=verified["bridge"]
    index=P.load(artifacts["new-index.json"])
    return (PM.canonical(I.watermark(index,artifacts["new-index.json"],None,local,minimum,
             verified["oldObservation"]["observedAt"],applied=b["appliedSequence"])),
             str(m["edgeSequence"]).encode() if m["edgeSequence"] else None)

def verify_commit(receipt_raw,marker_raw,artifacts,private,pem,*,machine_hash,local,now,
                  min_index=1,min_edge=1,pin=PM.PIN):
    PM.check(0<len(receipt_raw)<=2*1024*1024 and 0<len(marker_raw)<=4096,"record bounds")
    r=P.load(receipt_raw);marker=P.load(marker_raw)
    PM.check(isinstance(r,dict) and set(r)==FIELDS,"receipt schema")
    PM.check(type(r["schema"]) is int and r["schema"]==1 and r["kind"]=="project-commit-v1"
             and type(r["epoch"]) is int and r["epoch"]==1
             and r["identity"]==local and r["machineSha256"]==machine_hash and digest(machine_hash)
             and r["consent"] is True and r["confirmation"] is True,"receipt identity/consent")
    PM.check(isinstance(r["transactionId"],str) and re.fullmatch(r"[a-f0-9]{32}",r["transactionId"])
             and type(r["projectSequence"]) is int and r["projectSequence"]>0
             and type(now) is int and type(r["acceptedAt"]) is int and type(r["confirmedAt"]) is int
             and 0<r["acceptedAt"]<=r["confirmedAt"]<=now
             and all(isinstance(r[k],str) and U.BOOT_ID.fullmatch(r[k]) for k in ("oldBootId","newBootId"))
             and r["oldBootId"]!=r["newBootId"],"confirmation time/boot")
    for k in ("oldClosure","newClosure"):
        PM.check(isinstance(r[k],str) and re.fullmatch(r"/nix/store/[0-9a-df-np-sv-z]{32}-[^/]+",r[k]),"closure path")
    PM.check(r["oldClosure"]!=r["newClosure"],"closure did not change")
    for k in ("priorGeneration","confirmedGeneration"):
        PM.check(isinstance(r[k],str) and re.fullmatch(r"[1-9][0-9]*",r[k]),"generation")
    PM.check(int(r["confirmedGeneration"])>int(r["priorGeneration"]),"generation not advanced")
    for k in ("oldCatalogue","seedIndexSha256","stageBeforeSha256","stageAfterSha256","effectiveProofSha256"):
        PM.check(digest(r[k]),"digest schema")
    PM.check(r["stageBeforeSha256"]!=r["stageAfterSha256"],"source did not change")
    PM.check(set(artifacts)==ARTIFACTS and set(private)==PRIVATE,"proof names")
    PM.check(r["artifactHashes"]=={k:PM.sha(v) for k,v in artifacts.items()}
             and r["privateSnapshots"]=={k:nullable_hash(v) for k,v in private.items()},"evidence bytes changed")
    PM.check(isinstance(marker,dict) and type(marker.get("epoch")) is int and marker=={"kind":"project","epoch":1,"bridgeSha256":PM.sha(artifacts["bridge.json"])},
             "legacy marker not bound")
    verified=B.verify_public(artifacts["bridge.json"],artifacts["bridge.sig"],pem,
              migration_raw=artifacts["migration.json"],migration_sig=artifacts["migration.sig"],
              archive=artifacts["archive.zip"],old_index=artifacts["old-index.json"],
              old_signature=artifacts["old-index.sig"],new_index=artifacts["new-index.json"],
              new_signature=artifacts["new-index.sig"],local=local,old_inventory=r["oldInventory"],
              old_catalogue=r["oldCatalogue"],local_state=r["oldState"],
              local_index_raw=private["index"],local_edge_raw=private["edge"],
              applied_raw=private["applied"],project_sequence=0,previous_epoch=0,
              now=r["acceptedAt"],explicit_consent=True,pin=pin)
    old=P.load(artifacts["old-index.json"])
    new=P.load(artifacts["new-index.json"])
    PM.check(type(min_index) is int and 1<=min_index<=old["sequence"]<new["sequence"]
             and type(min_edge) is int and 1<=min_edge<=U.MAX_SEQUENCE
             and (verified["newEpoch"]["edgeSequence"]==0 or verified["newEpoch"]["edgeSequence"]>=min_edge)
             and r["projectSequence"]==verified["manifest"]["sequence"],
             "genesis floors or project sequence")
    seed_index,seed_applied=seed(verified,artifacts,local,min_index)
    PM.check(r["seedIndexSha256"]==PM.sha(seed_index) and
             r["seedAppliedSha256"]==nullable_hash(seed_applied),"seed differs")
    return {"receipt":r,"verified":verified,"seedIndex":seed_index,"seedApplied":seed_applied}
