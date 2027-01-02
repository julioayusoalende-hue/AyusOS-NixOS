"""Public migration bridge prototype. Read-only and synthetic tests only.

A public signed package must never bind machine-specific watermark bytes
(observedAt varies per installation). Bind exact signed index/edge and source
states; locally validate and snapshot private records for a future transaction.
No installed-state access, network, boot, source mutation or publication.
"""
import re
from pathlib import Path
import tempfile

import project_migration as PM
import stable_index as I
import stable_policy as SP
import update_system as U

GENESIS_EDGE = PM.sha(b"AYUSOS-GENESIS-NO-EDGE-v1")
FIELDS = {
    "schemaVersion","kind","product","productRelease","channel",
    "migrationSha256","projectSequence","fromEpoch","toEpoch",
    "oldIndexSha256","newIndexSha256","appliedSequence",
    "oldState","newState","issuedAt","expiresAt",
}


def local_record(raw, limit):
    if raw is None:
        return None
    PM.check(isinstance(raw,bytes) and 0 < len(raw) <= limit, "local record size")
    return PM.load(raw)


def applied_sequence(raw):
    if raw is None:
        return 0
    PM.check(isinstance(raw,bytes) and re.fullmatch(rb"[1-9][0-9]*\n?",raw)
             and len(raw)<=20,"applied sequence file")
    seq=int(raw)
    PM.check(0<seq<=U.MAX_SEQUENCE,"applied sequence range")
    return seq


def verify_public(raw,sig,pem,*,migration_raw,migration_sig,archive,
                  old_index,old_signature,new_index,new_signature,
                  local,old_inventory,old_catalogue,local_state,
                  local_index_raw,local_edge_raw,applied_raw,project_sequence,
                  previous_epoch,now,explicit_consent,pin=PM.PIN):
    local=SP.identity(PM.canonical(local))
    PM.verify_signature(raw,sig,pem,expected_pin=pin)
    b=PM.load(raw)
    PM.check(isinstance(b,dict) and set(b)==FIELDS,"public bridge fields")
    PM.check(type(b["schemaVersion"]) is int and b["schemaVersion"]==3 and
             (b["kind"],b["product"],b["productRelease"],b["channel"])==
             ("project-public-epoch-v3","AyusOS-NixOS",local["id"],"STABLE"),"public bridge identity")
    PM.check(type(now) is int and type(b["issuedAt"]) is int and type(b["expiresAt"]) is int and
             b["issuedAt"]<=now<b["expiresAt"] and 0<b["expiresAt"]-b["issuedAt"]<=604800,
             "public bridge freshness")
    PM.check(all(type(v) is int and 0<=v<=U.MAX_SEQUENCE for v in
                  (project_sequence,previous_epoch,b["projectSequence"],b["fromEpoch"],b["toEpoch"],b["appliedSequence"]))
             and b["projectSequence"]>project_sequence
             and b["fromEpoch"]==previous_epoch and b["toEpoch"]==previous_epoch+1,
             "epoch replay")
    PM.check(b["migrationSha256"]==PM.sha(migration_raw) and
             b["oldIndexSha256"]==PM.sha(old_index) and b["newIndexSha256"]==PM.sha(new_index),
             "signed public byte binding")
    # Use the ACTUAL old immutable index parser, not a shallow substitute.
    # A disposable directory carries only public PEM/signatures, never keys.
    with tempfile.TemporaryDirectory() as work:
        d=Path(work);key=d/"original-public.pem";key.write_bytes(pem)
        old,states,edges,_=I.verify(old_index,old_signature,key,local,state_dir=d,observed_at=now)
        new,_,_,_=I.verify(new_index,new_signature,key,local,state_dir=d,observed_at=now)
    applied=applied_sequence(applied_raw)
    for state in (b["oldState"],b["newState"],local_state):
        I.validate_state(state)
    PM.check(applied==b["appliedSequence"]==old["headSequence"] and
             local_state==b["oldState"]==old["head"] and
             local_state["sourceSha256"]==old_catalogue,
             "old signed head not installed")
    # Require explicit signed latest edge in the supplied old index for
    # non-genesis. Trimmed indexes without head proof require a new protocol.
    if applied==0:
        PM.check(not edges and old["baseSequence"]==0 and local_edge_raw is None,
                 "genesis edge history inconsistent")
        public_edge={"sequence":0,"sha256":GENESIS_EDGE}
    else:
        PM.check(edges and edges[-1][0]["sequence"]==applied,"missing signed applied head edge")
        obj,edge_raw,_=edges[-1]
        public_edge={"sequence":applied,"sha256":PM.sha(edge_raw)}
        mark=local_record(local_edge_raw,131072)
        PM.check(isinstance(mark,dict) and set(mark)=={"productRelease","channel","sequence","sha256","observedAt"}
                 and mark["productRelease"]==local["id"] and mark["channel"]=="STABLE"
                 and type(mark["sequence"]) is int and mark["sequence"]==applied
                 and mark["sha256"]==public_edge["sha256"]
                 and type(mark["observedAt"]) is int and obj["issuedAt"]<=mark["observedAt"]<=now,
                 "private applied edge record incompatible")
    prior=local_record(local_index_raw,131072)
    PM.check(prior is not None or (applied==0 and previous_epoch==0 and project_sequence==0),
             "missing prior index record")
    # Exact original history/watermark checks reject local ahead/fork/replay.
    # The returned observation is proof for this transaction, never written.
    observation=I.watermark(old,old_index,prior,local,1,now,applied=applied)
    public_index={"sequence":old["sequence"],"sha256":PM.sha(old_index)}
    manifest,_=PM.verify(migration_raw,migration_sig,pem,archive,
                        local={"productRelease":local["id"],"nixosRelease":local["nixosRelease"],"protocol":4},
                        old_inventory=old_inventory,old_catalogue=old_catalogue,
                        watermarks={"project":project_sequence,"edge":public_edge,"index":public_index},
                        now=now,explicit_consent=explicit_consent,expected_pin=pin)
    PM.check(manifest["sequence"]==b["projectSequence"] and
             b["newState"]["sourceSha256"]==manifest["targetCatalogueSha256"] and
             b["newState"]["nixpkgsSha256"]==b["oldState"]["nixpkgsSha256"] and
             b["newState"]["managedSha256"]==b["oldState"]["managedSha256"] and
             b["newState"]!=b["oldState"],"target state binding")
    PM.check(new["baseSequence"]==new["headSequence"]==applied and
             new["base"]==new["head"]==b["newState"] and not new["edges"] and
             new["major"] is None and new["sequence"]>old["sequence"],
             "new epoch genesis incompatible")
    # Per-device observations are stored and revalidated locally by a future
    # immutable root journal. Absence and empty file are distinct.
    snapshots={k:None if v is None else PM.sha(v) for k,v in
               {"index":local_index_raw,"edge":local_edge_raw,"applied":applied_raw}.items()}
    return {"bridge":b,"manifest":manifest,"oldObservation":observation,
            "privateSnapshots":snapshots,"newEpoch":{
                "epoch":b["toEpoch"],"indexSequence":new["sequence"],
                "edgeSequence":applied,"bridgeSha256":PM.sha(raw),
                "indexSha256":PM.sha(new_index),"migrationSha256":PM.sha(migration_raw)
            }}
