"""Explicit generation pruning for the authenticated stable maintenance service.
Requires same exclusive lock as updater and reauthenticates epoch proof.
"""
from pathlib import Path
import subprocess
import cleanup_plan as Q
import project_journal as J
import stable_policy as P
import epoch_runtime as R
import update_system as U

def clean(tx,key,cfg,fd,*,run=subprocess.run,auth=R.require,require_power=U.require_power,inventory=Q.inventory):
    deposit=tx.state/'project-epoch-1'
    def idle():
        legacy=[tx.gcroots/('ayusos-stable-'+tx.local['id']+'-'+name) for name in ('previous','candidate')]
        return (J.exists(deposit/'runtime-commit') and not any(J.exists(p) for p in
           (tx.journal,tx.hold,*tx.root_pair,*legacy,deposit/'runtime-next')))
    if not idle():return 'cleanup-held'
    auth(tx,key,cfg,fd)
    if not idle():return 'cleanup-held'
    receipt=P.load(J.read(deposit/'receipt.json',tx.owner,J.LIMITS['receipt.json']))
    previous=int(receipt['priorGeneration']);candidate=int(receipt['confirmedGeneration'])
    before=inventory(tx.profile,tx.owner)
    remove,keep=Q.plan(before,previous,candidate,tx.resolved(tx.booted))
    # Each retained generation was independently authenticated by require()
    # for the project pair; all other observed links are preserved by exact
    # inventory. Recheck before explicit mutation, not '+8' which could
    # remove a generation needed forever to authenticate the root receipt.
    require_power()
    if not idle():return 'cleanup-held'
    Q.revalidate(before,inventory(tx.profile,tx.owner),remove)
    if remove:
        run(['nix-env','--profile',str(tx.profile),'--delete-generations',*map(str,remove)],check=True,timeout=300)
    current,old=before;after=inventory(tx.profile,tx.owner)
    Q.require(after==(current,{g:old[g] for g in keep}),'unexpected generation deletion result')
    require_power()
    if not idle():return 'cleanup-held'
    # Reauthenticate all preserved critical roots and actual active state
    # after generation pruning and before store collection. Never delete a
    # root, source snapshot, journal or signed proof here.
    auth(tx,key,cfg,fd)
    Q.require(inventory(tx.profile,tx.owner)==after,'profile inventory changed before collection')
    run(['nix-store','--gc'],check=True,timeout=1800)
    Q.require(inventory(tx.profile,tx.owner)==after,'profile changed during collection')
    auth(tx,key,cfg,fd)
    return 'cleanup-complete'
