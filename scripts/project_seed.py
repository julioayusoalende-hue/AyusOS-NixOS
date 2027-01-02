"""LAB ONLY: post-boot epoch genesis validation and durable seed storage.

No dispatch, no network download, no automatic boot/confirmation. Future
immutable operator must perform these checks under the same maintenance lock.
"""
from pathlib import Path
import os
import re
import stable_policy as P
import stable_files as F
import stable_index as I
import update_system as U
import project_migration as PM
import project_plan as A
import project_evidence as E
import native_preflight as N
import stage_source as S
import effective_proof as G
import profile_adapter as C
import project_journal as J

SUFFIX="-stable-1.0-STABLE-epoch-1"
INDEX="verified-index"+SUFFIX+".json"
APPLIED="update-sequence"+SUFFIX
ABSENT=("verified"+SUFFIX+".json","check"+SUFFIX+".json","prepared-system"+SUFFIX+".json",
        "update-notice"+SUFFIX+".json","stable-protected"+SUFFIX+".json")
ROOT_NAMES=("ayusos-project-epoch-1-previous","ayusos-project-epoch-1-candidate")

def native_confirmation(tx,plan,artifacts,private,key,cfg,*,machine_hash,now,confirmed,
                        pin=PM.PIN,compare=G.compare):
    # All caller input is independently validated. Confirmation is explicit;
    # after *durable* recording an operator may resume that same consent only.
    channel=tx.set_trust(key,cfg)
    PM.check(channel["keySha256"]==pin,"key pin changed")
    result=A.verify(plan,artifacts,private,key.read_bytes(),machine_hash=machine_hash,
                    local=tx.local,now=now,min_index=channel["minSequence"],
                    min_edge=channel["minEdgeSequence"],pin=pin)
    old=plan["oldClosure"];new=plan["newClosure"]
    PM.check(tx.resolved(tx.booted)==new and tx.resolved(tx.profile)==new
             and tx.boot_identity()!=plan["oldBootId"],"candidate not booted")
    m=re.fullmatch(r"system-([1-9][0-9]*)-link",Path(os.readlink(tx.profile)).name)
    PM.check(bool(m),"no selected generation link")
    gen=m[1]
    tx.verify_prior_link(plan["priorGeneration"],old)
    tx.verify_prior_link(gen,new)
    tx.verify_rollback_program(old)
    PM.check(all(C.secure_root(tx,tx.gcroots/r,c) for r,c in zip(ROOT_NAMES,(old,new))),"project roots absent")
    holder=tx.source.parent/plan["stageHolder"]
    stage=holder/"source"
    S.verify_stage(tx.source,stage,plan["stageProof"],owner=tx.owner,phase="after")
    F.closure_catalogue(Path(old),plan["oldCatalogue"],tx.owner)
    N.verify_new_closure(tx,Path(new),key,cfg,result["verified"]["manifest"])
    tx.check_managed_path()
    current=F.catalogue(tx.source,Path(new),tx.owner)
    lock=P.load(tx.lock.read_bytes())
    state=I.state(lock["nodes"]["nixpkgs"]["locked"],U.sha(tx.managed.read_bytes()),F.sha(F.canonical(current)))
    PM.check(state==result["verified"]["bridge"]["newState"],"booted state changed")
    PM.check(compare(tx.source,stage)==plan["effectiveProof"],"effective configuration changed")
    PM.check(N.read_private(tx,tx.index_cache,131072)==private["index"]
             and N.read_private(tx,tx.cache,131072)==private["edge"]
             and N.read_private(tx,tx.sequence,20)==private["applied"]
             and E.nullable_hash(N.read_private(tx,tx.prepared,131072))==plan["legacyPreparedSha256"],
             "legacy evidence changed during transition")
    PM.check(tx.resolved(tx.profile)==new and tx.resolved(tx.booted)==new,"boot/profile changed")
    receipt=A.receipt_from_confirmed(plan,boot_id=tx.boot_identity(),selected=new,booted=new,
                          generation=gen,when=now,confirmed=confirmed)
    return receipt,result

def install_seed(j,plan,result,receipt,*,gcroots,owner):
    """Only storage; operator must call native_confirmation immediately prior.
    The receipt must already be durably preserved as explicit confirmation."""
    journal,_,_=j.authenticate_storage(plan)
    PM.check(journal["phase"]=="confirming","not confirming")
    raw=PM.canonical(receipt)
    PM.check(J.read(j.deposit/"confirmation.json",owner,J.LIMITS["confirmation.json"])==raw,
             "confirmation not durable")
    index=result["seedIndex"];applied=result["seedApplied"]
    PM.check(PM.sha(index)==plan["seedIndexSha256"] and E.nullable_hash(applied)==plan["seedAppliedSha256"],
             "seed digest mismatch")
    PM.check(all(not J.exists(j.state/name) for name in ABSENT),"unexpected epoch state")
    J.secure_directory(gcroots,owner)
    PM.check(all(not J.exists(gcroots/("ayusos"+SUFFIX+"-"+end)) for end in ("previous","candidate")),
             "unexpected routine roots")
    # Never overwrite nonidentical bytes. Interruption after index file is
    # safely resumable only in the same authenticated confirming phase.
    existing_index=J.read(j.state/INDEX,owner,131072,optional=True)
    existing_applied=J.read(j.state/APPLIED,owner,20,optional=True)
    PM.check(existing_index is None or existing_index==index,"unexpected prior index")
    PM.check(existing_applied is None or existing_applied==applied,"unexpected applied sequence")
    J.put_identical(j.state/INDEX,index,owner,131072)
    if applied is not None:
        J.put_identical(j.state/APPLIED,applied,owner,20)
    j.advance(plan,"confirming","seeded")
