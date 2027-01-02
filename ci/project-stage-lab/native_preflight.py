"""LAB ONLY: preflight adapter using exact frozen 1.0 trust and state logic.

Never execute a downloaded module here. A future pinned immutable launcher
owns this code and the caller must hold the shared maintenance flock.
"""
import os
from pathlib import Path
import re
import stat
import stable_policy as P
import stable_files as F
import stable_index as I
import update_system as U
import public_bridge as B
import project_migration as PM
import stage_source as S

def read_private(tx,path,limit):
    tx.secure_private(path)
    if not path.exists():return None
    if not 0<path.stat().st_size<=limit:raise ValueError("private watermark size")
    return path.read_bytes()

def local_preflight(tx,key,cfg,*,require_power=U.require_power):
    cfg=tx.set_trust(key,cfg)
    PM.check(cfg["schemaVersion"]==I.SCHEMA,"only original signed index runtime")
    tx.secure_state()
    require_power()
    # Do NOT invoke recover: this code must not modify prior state. If prior
    # transactions or ambiguous generation records exist the user must first
    # reconcile them through the original updater.
    PM.check(tx._protected() is None and not tx.journal.exists() and not tx.journal.is_symlink(),
             "legacy transaction pending")
    boot=tx.boot_identity();old=tx.resolved(tx.booted)
    PM.check(bool(boot and old and tx.resolved(tx.profile)==old),"selected boot differs")
    match=re.fullmatch(r"system-([1-9][0-9]*)-link",Path(os.readlink(tx.profile)).name)
    PM.check(bool(match),"previous generation link")
    gen=match[1]
    tx.verify_prior_link(gen,old);tx.recent_prior(gen,7);tx.verify_rollback_program(old)
    tx.verify_closure(old)
    applied_raw=read_private(tx,tx.sequence,20)
    applied=B.applied_sequence(applied_raw)
    # Frozen confirm_booted releases its hold/roots but retains the prepared
    # record. Do not deadlock a device that has already accepted an ordinary
    # edge; require exact confirmed boot identity and applied sequence.
    prepared=tx.prepared_record()
    if prepared is not None:
        PM.check(applied>0 and prepared["sequence"]==applied
                 and prepared["target"]==old and prepared["preparedBootId"]!=boot,
                 "legacy prepared boot pending or mismatched")
    else:
        PM.check(applied==0,"missing prior prepared evidence")
    # Independently recompute from real outer source AND immutable actual
    # booted system catalogue. No source/catalogue validity from marker.
    tx.check_managed_path()
    complete,inventory=S.inspect_tree(tx.source,tx.owner)
    actual=F.catalogue(tx.source,Path(old),tx.owner)
    lock=P.load(tx.lock.read_bytes())
    state=I.state(lock["nodes"]["nixpkgs"]["locked"],U.sha(tx.managed.read_bytes()),
                  F.sha(F.canonical(actual)))
    # Ensure immutable current source matches actual effective trust. New
    # closure is checked separately after Nix build.
    etc=Path(old)/"etc/ayusos"
    PM.check((etc/"stable-update-public.pem").read_bytes()==key.read_bytes(),
             "old generation key changed")
    old_cfg=P.channel_config((etc/"stable-channel.json").read_bytes(),tx.local,key.read_bytes())
    PM.check(old_cfg==cfg,"old generation channel changed")
    PM.check(tx.boot_identity()==boot and tx.resolved(tx.booted)==old and tx.resolved(tx.profile)==old,
             "generation changed during preflight")
    return {"bootId":boot,"old":old,"generation":gen,"identity":tx.local,
            "inventory":inventory,"catalogue":state["sourceSha256"],"state":state,
            "fullSource":F.snapshot_digest(complete),
            "indexRaw":read_private(tx,tx.index_cache,131072),
            "edgeRaw":read_private(tx,tx.cache,131072),
            "appliedRaw":applied_raw,
            "preparedRaw":read_private(tx,tx.prepared,131072)}

def recheck_same(tx,key,cfg,previous,*,require_power=U.require_power):
    now=local_preflight(tx,key,cfg,require_power=require_power)
    PM.check(now==previous,"legacy preflight changed")
    return now

def verify_new_closure(tx,closure,key,config_raw,manifest):
    # The current identity is deliberately not bumped for this code-class
    # update. The original signed authority and all channel policy are still
    # the same local config (epoch selection lives in separate signed proof).
    cfg=tx.set_trust(key,config_raw)
    tx.verify_closure(str(closure))
    new_catalogue=F.closure_catalogue(closure,manifest["targetCatalogueSha256"],tx.owner)
    etc=closure/"etc/ayusos"
    PM.check((etc/"stable-update-public.pem").read_bytes()==key.read_bytes(),
             "new generation key changed")
    candidate_cfg=P.channel_config((etc/"stable-channel.json").read_bytes(),tx.local,key.read_bytes())
    PM.check(candidate_cfg==cfg,"new generation channel changed")
    return new_catalogue
