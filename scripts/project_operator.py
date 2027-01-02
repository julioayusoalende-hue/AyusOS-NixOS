"""LAB ONLY: one locked, explicitly consented migration transaction.

No entrypoint yet. Callers must be a pinned trusted operator and pass real
frozen coordinator paths. This module does not publish or reboot.
"""
import os
from pathlib import Path
import tempfile
import time
import uuid
import re
import stable_policy as P
import stable_files as F
import stable_index as I
import update_system as U
import project_migration as PM
import public_bridge as B
import project_plan as A
import project_evidence as E
import project_journal as J
import project_seed as D
import native_preflight as N
import stage_source as S
import effective_proof as G
import profile_adapter as C

def authenticate_public(pre,artifacts,key,*,local,now,consent,pin):
    PM.check(set(artifacts)==E.ARTIFACTS and consent is True,"explicit consent or artifacts missing")
    return B.verify_public(artifacts["bridge.json"],artifacts["bridge.sig"],key.read_bytes(),
        migration_raw=artifacts["migration.json"],migration_sig=artifacts["migration.sig"],
        archive=artifacts["archive.zip"],old_index=artifacts["old-index.json"],
        old_signature=artifacts["old-index.sig"],new_index=artifacts["new-index.json"],
        new_signature=artifacts["new-index.sig"],local=local,old_inventory=pre["inventory"],
        old_catalogue=pre["catalogue"],local_state=pre["state"],
        local_index_raw=pre["indexRaw"],local_edge_raw=pre["edgeRaw"],applied_raw=pre["appliedRaw"],
        project_sequence=0,previous_epoch=0,now=now,explicit_consent=True,pin=pin)

def make_plan(pre,stage,proof,build,verified,artifacts,private,*,machine_hash,local,accepted,minimum,transaction):
    idx,applied=E.seed(verified,artifacts,local,minimum)
    PM.check(pre["fullSource"]==proof["before"],"staged source differs from preflight")
    return {"schema":1,"kind":"project-plan-v1","transactionId":transaction,
        "machineSha256":machine_hash,"identity":local,"epoch":1,
        "projectSequence":verified["manifest"]["sequence"],"acceptedAt":accepted,"consent":True,
        "oldBootId":pre["bootId"],"oldClosure":pre["old"],"newClosure":build["new"],
        "priorGeneration":pre["generation"],"oldInventory":pre["inventory"],
        "oldCatalogue":pre["catalogue"],"oldState":pre["state"],
        "privateSnapshots":{k:E.nullable_hash(v) for k,v in private.items()},
        "artifactHashes":{k:PM.sha(v) for k,v in artifacts.items()},
        "stageHolder":stage.parent.name,"stageProof":proof,"effectiveProof":build["effective"],
        "legacyPreparedSha256":E.nullable_hash(pre["preparedRaw"]),
        "seedIndexSha256":PM.sha(idx),"seedAppliedSha256":E.nullable_hash(applied)}

def verify_plan(tx,plan,artifacts,private,key,cfg,*,machine_hash,now,pin):
    channel=tx.set_trust(key,cfg)
    PM.check(channel["keySha256"]==pin,"key pin changed")
    return A.verify(plan,artifacts,private,key.read_bytes(),machine_hash=machine_hash,
            local=tx.local,now=now,min_index=channel["minSequence"],
            min_edge=channel["minEdgeSequence"],pin=pin)

def roots(tx):return [tx.gcroots/r for r in D.ROOT_NAMES]

def stage_path(tx,plan):return tx.source.parent/plan["stageHolder"]/"source"

def stage_phase(tx,plan):
    stage=stage_path(tx,plan)
    # Detect exact completed EXCHANGE after loss of power before journal advance.
    # No partial directory state or path guessed from filesystem is permitted.
    current,_=S.inspect_tree(tx.source,tx.owner)
    digest=F.snapshot_digest(current)
    phase="before" if digest==plan["stageProof"]["before"] else "after" if digest==plan["stageProof"]["after"] else None
    PM.check(phase is not None,"source differs from both signed snapshots")
    S.verify_stage(tx.source,stage,plan["stageProof"],owner=tx.owner,phase=phase)
    return phase

def live_guard(tx,plan,private,verified,key,cfg):
    """Check all *actual* state, not just serialized intent. Both closures and
    both source trees retained during transaction, including rollback."""
    old,new=plan["oldClosure"],plan["newClosure"]
    tx.verify_prior_link(plan["priorGeneration"],old)
    tx.verify_rollback_program(old);tx.verify_rollback_program(new)
    N.verify_new_closure(tx,Path(new),key,cfg,verified["manifest"])
    F.closure_catalogue(Path(old),plan["oldCatalogue"],tx.owner)
    PM.check(tx.resolved(tx.booted) in (old,new) and tx.resolved(tx.profile) in (old,new),
             "unexpected boot or selected closure")
    PM.check(N.read_private(tx,tx.index_cache,131072)==private["index"]
             and N.read_private(tx,tx.cache,131072)==private["edge"]
             and N.read_private(tx,tx.sequence,20)==private["applied"]
             and E.nullable_hash(N.read_private(tx,tx.prepared,131072))==plan["legacyPreparedSha256"],
             "legacy evidence changed during transition")
    phase=stage_phase(tx,plan)
    tx.check_managed_path()
    current=F.catalogue(tx.source,Path(old if phase=="before" else new),tx.owner)
    lock=P.load(tx.lock.read_bytes())
    state=I.state(lock["nodes"]["nixpkgs"]["locked"],U.sha(tx.managed.read_bytes()),F.sha(F.canonical(current)))
    PM.check(state==verified["bridge"]["oldState" if phase=="before" else "newState"],
             "actual source/pin/catalogue changed")
    return phase

def prepare(tx,key,cfg,artifacts,*,machine_hash,consent,clock=lambda:int(time.time()),pin=PM.PIN):
    PM.check(consent is True,"explicit preparation consent required")
    with J.maintenance(tx.state,tx.owner) as j:
        PM.check(not J.exists(j.deposit) and not J.exists(j.journal) and not J.exists(j.marker),
                 "existing project evidence requires reconciliation")
        pre=N.local_preflight(tx,key,cfg)
        channel=tx.set_trust(key,cfg)
        now=clock()
        v=authenticate_public(pre,artifacts,key,local=tx.local,now=now,consent=consent,pin=pin)
        PM.check(not any(J.exists(r) for r in roots(tx)),"unexpected project roots")
        stage,proof=S.create_stage(tx.source,tx.source.parent,artifacts["archive.zip"],v,owner=tx.owner)
        build_dir=Path(tempfile.mkdtemp(prefix="project-build-",dir=tx.state))
        U.sync_dir(tx.state)
        built=C.prepare_build(tx,stage,proof,pre,key,cfg,v["manifest"],build_dir)
        private=A.private_bytes(pre)
        plan=make_plan(pre,stage,proof,built,v,artifacts,private,machine_hash=machine_hash,
              local=tx.local,accepted=now,minimum=channel["minSequence"],transaction=uuid.uuid4().hex)
        verify_plan(tx,plan,artifacts,private,key,cfg,machine_hash=machine_hash,now=clock(),pin=pin)
        N.recheck_same(tx,key,cfg,pre)
        U.require_power()
        j.store_plan(plan,artifacts,private)
        j.arm(plan)
        # Reuse the exact resume path below, still under same lock.
        return _advance_prepare(j,tx,key,cfg,machine_hash=machine_hash,now=clock(),pin=pin)

def _load(j,tx,key,cfg,*,machine_hash,now,pin):
    plan,artifacts,private=j.load_plan()
    result=verify_plan(tx,plan,artifacts,private,key,cfg,machine_hash=machine_hash,now=now,pin=pin)
    phase=live_guard(tx,plan,private,result["verified"],key,cfg)
    # Repair missing legacy marker only at the first pre-exchange phase and
    # only if the original boot and selected closure still match.
    armed=j.record()["phase"]=="armed"
    if armed:
        PM.check(phase=="before" and tx.resolved(tx.booted)==tx.resolved(tx.profile)==plan["oldClosure"]
                 and tx.boot_identity()==plan["oldBootId"],"armed transaction not in original boot")
    journal,_,_=j.authenticate_storage(plan,repair_armed_marker=armed)
    return plan,artifacts,private,result,phase,journal["phase"]

def _advance_prepare(j,tx,key,cfg,*,machine_hash,now,pin):
    plan,_,_,_,phase,status=_load(j,tx,key,cfg,machine_hash=machine_hash,now=now,pin=pin)
    old,new=plan["oldClosure"],plan["newClosure"]
    if status=="await-voluntary-boot":
        PM.check(phase=="after" and tx.resolved(tx.profile)==new,"prepared state changed")
        return status
    PM.check(status in J.PHASES[:5],"transaction is no longer preparing")
    PM.check(tx.boot_identity()==plan["oldBootId"] and tx.resolved(tx.booted)==old,
             "old boot no longer active; explicit recovery required")
    PM.check(tx.resolved(tx.profile)==old or status=="selecting","profile selected prematurely")
    U.require_power()
    if status=="armed":
        for r,c in zip(roots(tx),(old,new)):C.protect_closure(tx,r,c)
        j.advance(plan,"armed","roots-ready");status="roots-ready"
    PM.check(all(C.secure_root(tx,r,c) for r,c in zip(roots(tx),(old,new))),"protected roots missing")
    if status=="roots-ready":
        PM.check(phase=="before","exchange occurred before durable intent")
        j.advance(plan,"roots-ready","exchanging");status="exchanging"
    if status=="exchanging":
        U.require_power()
        if phase=="before":
            S.exchange_stage(tx.source,stage_path(tx,plan),plan["stageProof"],owner=tx.owner,phase="before")
        PM.check(stage_phase(tx,plan)=="after","exchange not completed")
        j.advance(plan,"exchanging","source-exchanged");status="source-exchanged"
    else:
        PM.check(stage_phase(tx,plan)=="after","source not exchanged")
    if status=="source-exchanged":
        j.advance(plan,"source-exchanged","selecting");status="selecting"
    C.select_next_boot(tx,old,new,plan["priorGeneration"],plan["oldBootId"],roots(tx))
    j.advance(plan,"selecting","await-voluntary-boot")
    return "await-voluntary-boot"

def resume_prepare(tx,key,cfg,*,machine_hash,clock=lambda:int(time.time()),pin=PM.PIN):
    with J.maintenance(tx.state,tx.owner) as j:
        return _advance_prepare(j,tx,key,cfg,machine_hash=machine_hash,now=clock(),pin=pin)

def confirm(tx,key,cfg,*,machine_hash,consent,clock=lambda:int(time.time()),pin=PM.PIN):
    """Confirm real voluntary boot. Persist the exact receipt once, then
    revalidate same consent and boot on resume. Do not release guards yet."""
    with J.maintenance(tx.state,tx.owner) as j:
        now=clock()
        plan,artifacts,private,_,phase,status=_load(j,tx,key,cfg,machine_hash=machine_hash,now=now,pin=pin)
        PM.check(status in ("await-voluntary-boot","confirming","seeded") and phase=="after",
                 "not ready to confirm")
        raw=J.read(j.deposit/"confirmation.json",tx.owner,J.LIMITS["confirmation.json"],optional=True)
        if raw is not None:
            PM.check(status!="await-voluntary-boot","premature confirmation")
            recorded=P.load(raw)
            PM.check(type(recorded.get("confirmedAt")) is int and recorded["confirmedAt"]<=now,
                     "invalid confirmation time")
            when=recorded["confirmedAt"]
        else:
            PM.check(consent is True and status!="seeded","affirmative boot confirmation required")
            when=now
        receipt,result=D.native_confirmation(tx,plan,artifacts,private,key,cfg,
                machine_hash=machine_hash,now=when,confirmed=True,pin=pin)
        receipt_raw=PM.canonical(receipt)
        if raw is not None:PM.check(receipt_raw==raw,"confirmation changed; do not invent consent")
        if status=="await-voluntary-boot":
            j.advance(plan,"await-voluntary-boot","confirming");status="confirming"
        if status=="confirming":
            j.write_confirmation(plan,receipt)
            D.install_seed(j,plan,result,receipt,gcroots=tx.gcroots,owner=tx.owner)
        # independently reauthenticate historic evidence and seed bytes
        channel=tx.set_trust(key,cfg)
        E.verify_commit(receipt_raw,J.read(j.marker,tx.owner,4096),artifacts,private,key.read_bytes(),
             machine_hash=machine_hash,local=tx.local,now=now,min_index=channel["minSequence"],
             min_edge=channel["minEdgeSequence"],pin=pin)
        PM.check(J.read(tx.state/D.INDEX,tx.owner,131072)==result["seedIndex"]
                 and J.read(tx.state/D.APPLIED,tx.owner,20,optional=True)==result["seedApplied"],
                 "seed changed before durable receipt")
        j.write_receipt(plan,receipt_raw)
        j.advance(plan,"seeded","committed")
        # Intentionally retain the journal, roots and old source until the
        # actual epoch runtime/rollback policy is integrated.
        return "committed-runtime-pending"

def rollback(tx,key,cfg,*,machine_hash,consent,clock=lambda:int(time.time()),pin=PM.PIN):
    """Deliberate rollback before commit; restore exact old source and
    selected generation, not a live switch. Retain all guards and evidence."""
    PM.check(consent is True,"explicit rollback consent required")
    with J.maintenance(tx.state,tx.owner) as j:
        plan,_,_,_,phase,status=_load(j,tx,key,cfg,machine_hash=machine_hash,now=clock(),pin=pin)
        PM.check(status in (*J.PHASES[:-1],"rolling-back","rollback-held"),"cannot rollback committed epoch here")
        old,new=plan["oldClosure"],plan["newClosure"]
        selected=tx.resolved(tx.profile)
        if status=="rollback-held":
            PM.check(phase=="before" and selected==old,"rollback state changed")
            return status
        U.require_power()
        if status!="rolling-back":
            j.advance(plan,status,"rolling-back")
        for r,c in zip(roots(tx),(old,new)):C.protect_closure(tx,r,c)
        if phase=="after":
            S.exchange_stage(tx.source,stage_path(tx,plan),plan["stageProof"],owner=tx.owner,phase="after")
        PM.check(stage_phase(tx,plan)=="before","old source not restored")
        tx.verify_prior_link(plan["priorGeneration"],old)
        tx.verify_rollback_program(old)
        U.require_power()
        if tx.resolved(tx.profile)!=old:
            # Select the actual prior system link, not an arbitrary store path.
            C.run_safely(["nix-env","--profile",str(tx.profile),"--switch-generation",plan["priorGeneration"]],timeout=180)
        PM.check(tx.resolved(tx.profile)==old,"old profile not selected")
        C.run_safely([old+"/bin/switch-to-configuration","boot"],timeout=600)
        os.sync()
        PM.check(tx.resolved(tx.profile)==old and stage_phase(tx,plan)=="before","rollback state changed")
        j.advance(plan,"rolling-back","rollback-held")
        return "rollback-held"
