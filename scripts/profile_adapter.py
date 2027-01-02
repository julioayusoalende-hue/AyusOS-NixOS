"""LAB ONLY: native closure/next-boot profile primitives for the project journal.

No CLI or root auto-execution. A future pinned operator owns this code, holds
maintenance.lock, authenticates the signed bundle, rechecks local proof, writes
the durable transaction phase BEFORE invoking these primitives, and confirms
only a voluntary boot. No production recovery orchestration here.
"""
import os
from pathlib import Path
import stat
import subprocess
import stable_policy as P
import update_system as U
import project_migration as PM
import native_preflight as N
import stage_source as S
import effective_proof as E

def run_safely(args,*,run=subprocess.run,**kw):
    try:return run(args,check=True,**kw)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired,OSError):
        raise ValueError("native Nix operation refused") from None

def secure_root(tx,root,expected=None):
    tx.secure_dir(root.parent)
    if root.exists() or root.is_symlink():
        PM.check(root.is_symlink() and root.lstat().st_uid==tx.owner
                 and expected is not None and tx.resolved(root)==expected,
                 "unexpected project root")
        return True
    return False

def protect_closure(tx,root,closure):
    # This is expected to be called after journal/marker intent is durable.
    tx.verify_closure(closure)
    if not secure_root(tx,root,closure):
        root.symlink_to(closure)
        U.sync_dir(root.parent)
    PM.check(secure_root(tx,root,closure),"missing project root")

def prepare_build(tx,stage,proof,preflight,key,cfg,manifest,build_dir,
                  *,run=subprocess.run,require_power=U.require_power,compare=E.compare):
    # build_dir is a persistent private work dir declared in the journal,
    # not a caller-directed filesystem path.
    tx.secure_dir(build_dir)
    PM.check(build_dir.parent==tx.state and build_dir.name.startswith("project-build-"),"unexpected build workspace")
    PM.check(stat.S_IMODE(build_dir.stat().st_mode)==0o700,"build workspace must be private")
    S.verify_stage(tx.source,stage,proof,owner=tx.owner,phase="before")
    N.recheck_same(tx,key,cfg,preflight,require_power=require_power)
    effective=compare(tx.source,stage)
    require_power()
    result=build_dir/"result"
    PM.check(not result.exists() and not result.is_symlink(),"build result already exists")
    run_safely(["nixos-rebuild","build","--flake","path:"+str(stage)+"#ayusos","--no-write-lock-file"],
               run=run,cwd=build_dir,timeout=3600)
    PM.check(result.is_symlink() and result.lstat().st_uid==tx.owner,"build has no owned result root")
    closure=tx.resolved(result)
    PM.check(bool(closure) and closure!=preflight["old"],"candidate closure missing or unchanged")
    N.verify_new_closure(tx,Path(closure),key,cfg,manifest)
    tx.verify_rollback_program(closure)
    S.verify_stage(tx.source,stage,proof,owner=tx.owner,phase="before")
    PM.check(compare(tx.source,stage)==effective,"effective system changed during build")
    N.recheck_same(tx,key,cfg,preflight,require_power=require_power)
    # nixos-rebuild result out-link roots the candidate. Caller preserves it,
    # then writes durable marker/journal intent and explicit project roots
    # before any source exchange, never deleting this out-link prematurely.
    return {"new":closure,"effective":effective,"result":str(result)}

def select_next_boot(tx,old,new,generation,prepared_boot_id,roots,*,run=subprocess.run,
                     require_power=U.require_power):
    """Call only in authenticated 'selecting' journal phase after exchange.
    Idempotent under an interruption between selecting profile and writing
    GRUB: rerun the exact new immutable boot program, never switch live.
    """
    require_power()
    PM.check(tx.boot_identity()==prepared_boot_id and tx.resolved(tx.booted)==old,
             "old boot no longer active")
    tx.verify_prior_link(generation,old);tx.verify_rollback_program(new)
    tx.verify_closure(new)
    PM.check(all(secure_root(tx,p,c) for p,c in zip(roots,(old,new))) and len(roots)==2,
             "project roots incomplete")
    current=tx.resolved(tx.profile)
    PM.check(current in (old,new),"unrelated selected profile")
    if current==old:
        run_safely(["nix-env","--profile",str(tx.profile),"--set",new],run=run,timeout=180)
    PM.check(tx.resolved(tx.profile)==new,"new profile not selected")
    require_power()
    run_safely([new+"/bin/switch-to-configuration","boot"],run=run,timeout=600)
    os.sync()
    PM.check(tx.resolved(tx.profile)==new and tx.resolved(tx.booted)==old
             and tx.boot_identity()==prepared_boot_id,"next boot selection changed")
    return "await-voluntary-boot"
