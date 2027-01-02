"""Epoch 1 LAB. Caller holds the shared exclusive lock throughout dispatch."""
import base64
import json
import os
import re
import time
from pathlib import Path
import project_plan as A
import project_evidence as E
import project_journal as J
import project_migration as M
import stable_index as I
import stable_policy as P
import stable_files as F
import update_system as U

check=M.check
LIMIT=6*1024*1024
PIN=M.PIN
ROOT='https://raw.githubusercontent.com/julioayusoalende-hue/AyusOS-NixOS/stable-channel'

def machine():
    data=Path('/etc/machine-id').read_bytes()
    check(re.fullmatch(rb'[0-9a-f]{32}\n?',data) and data.strip()!=b'0'*32,'machine identity')
    return M.sha(data.strip())

def encode(raw,sig,when):
    return F.canonical(dict(index=base64.b64encode(raw).decode(),
                            signature=base64.b64encode(sig).decode(),observedAt=when))

class Chain:
    """One complete signed prefix plus, during replacement, one intent."""
    def __init__(self,tx,j,key,seed,minimum,confirmed):
        self.tx,self.key,self.seed,self.minimum=tx,key,P.load(seed),minimum
        self.confirmed=confirmed
        self.head=j.deposit/'runtime-head'
        self.pending=j.deposit/'runtime-next'
        self.floor=tx.state/'epoch-1-index-anchor'

    def verify(self,data,prior):
        obj=P.load(data)
        P.exact(obj,{'index','signature','observedAt'})
        raw=I.decode(obj['index'],I.MAX_INDEX)
        sig=I.decode(obj['signature'],U.MAX_SIGNATURE)
        at=obj['observedAt']
        v=I.verify(raw,sig,self.key,self.tx.local,state_dir=self.tx.state,observed_at=at)
        index=v[0]
        base=self.seed['history'][0]
        check(index['baseSequence']==base['sequence'] and index['base']==base['state'],'epoch prefix')
        mark=I.watermark(index,raw,prior,self.tx.local,self.minimum,at)
        check(mark==self.seed or at>=self.confirmed,'predates confirmation')
        check(len(F.canonical(mark))<=131072,'mark limit')
        return mark,v

    def load(self):
        t=self.tx
        current=J.read(t.index_cache,t.owner,131072)
        mark,v=self.verify(J.read(self.head,t.owner,LIMIT),self.seed)
        floor=J.read(self.floor,t.owner,64)
        pending=J.read(self.pending,t.owner,LIMIT,optional=True)
        if pending is not None:
            nxt,nv=self.verify(pending,mark)
            check(current in (F.canonical(mark),F.canonical(nxt)),'intent mismatch')
            check(floor in (F.sha(F.canonical(mark)).encode(),F.sha(F.canonical(nxt)).encode()),'intent floor')
            check(not J.exists(t.hold) and not J.exists(t.journal),'intent during transaction')
            self.finish(nxt)
            mark,v=nxt,nv
        else:
            check(floor==F.sha(current).encode() and current==F.canonical(mark),'checkpoint mismatch')
        self.mark,self.v=mark,v

    def finish(self,mark):
        U.atomic(self.tx.index_cache,F.canonical(mark))
        U.atomic(self.floor,F.sha(F.canonical(mark)).encode())
        os.replace(self.pending,self.head)
        U.sync_dir(self.head.parent)

    def observe(self,raw,sig,when,expected):
        data=encode(raw,sig,when)
        mark,v=self.verify(data,self.mark)
        check(mark==expected and not J.exists(self.pending),'stale observation')
        J.put_identical(self.pending,data,self.tx.owner,LIMIT)
        self.finish(mark)
        self.mark,self.v=mark,v

def root(tx,path,target):
    check(path.is_symlink() and path.lstat().st_uid==tx.owner and tx.resolved(path)==target,'root mismatch')

def state(tx,closure):
    catalogue=F.catalogue(tx.source,Path(closure),tx.owner)
    return I.state(P.load(tx.lock.read_bytes())['nodes']['nixpkgs']['locked'],
                   U.sha(tx.managed.read_bytes()),F.sha(F.canonical(catalogue)))

def native_channel(t,target):
    key,cfg=t.trust
    etc=Path(target)/'etc/ayusos'
    pem=key.read_bytes()
    check((etc/'stable-update-public.pem').read_bytes()==pem
          and P.channel_config((etc/'stable-channel.json').read_bytes(),t.local,pem)==P.channel_config(cfg,t.local,pem),
          'closure channel')

def live(t,r,chain,minimum):
    t.secure_state()
    t.check_managed_path()
    boot,selected=t.resolved(t.booted),t.resolved(t.profile)
    check(t.boot_identity() and boot and selected,'boot identity')
    link=Path(os.readlink(t.profile))
    match=re.fullmatch(r'system-([1-9][0-9]*)-link',link.name)
    check(match and link in (Path(link.name),t.profile.parent/link.name),'profile link')
    t.verify_prior_link(match[1],selected)
    for path in {boot,selected}:
        t.verify_closure(path)
        native_channel(t,path)
    seq=J.read(t.sequence,t.owner,20,optional=True)
    check(seq is None or re.fullmatch(rb'[1-9][0-9]*',seq),'sequence encoding')
    applied=int(seq or b'0')
    _,states,edges,_=chain.v
    points=dict(states)
    check(applied in points and all(e['sequence']>=minimum for e,_,_ in edges),'applied outside epoch')
    J.read(t.prepared,t.owner,131072,optional=True)
    prep=t.prepared_record()
    cache=J.read(t.cache,t.owner,131072,optional=True)
    if cache:
        seen=P.load(cache)
        P.exact(seen,{'productRelease','channel','sequence','sha256','observedAt'})
        check(type(seen['sequence']) is int and type(seen['observedAt']) is int
              and r['confirmedAt']<=seen['observedAt']<=chain.mark['observedAt']
              and seen['channel']==P.CHANNEL and seen['productRelease']==t.local['id']
              and any(e['sequence']==seen['sequence']>=applied and F.sha(raw)==seen['sha256']
                      for e,raw,_ in edges),'edge watermark')
    else:check(applied==states[0][0],'missing edge')
    hold=t._protected()
    journal=J.read(t.journal,t.owner,8*1024*1024,optional=True)
    if not hold:
        check(not journal and selected==boot,'unprotected divergence')
        if applied==states[0][0]:
            check(not prep and boot==r['newClosure'],'genesis closure')
        else:
            check(prep and prep['sequence']==applied and prep['target']==boot,'prepared closure')
        check(state(t,boot)==points[applied],'installed state')
        return
    edge=t.authenticate_hold(hold,*t.trust)
    t.validate_watermark(hold,allow_newer=False)
    n=hold['sequence']
    i=next(i for i,(e,_,_) in enumerate(edges) if e==edge)
    prev=states[i][0]
    old,new=hold['old'],hold['new']
    check(applied in (prev,n) and old!=new and {selected,boot}<={old,new},'held endpoints')
    t.verify_prior_link(hold['generation'],old)
    for p,target,digest in zip(t.root_pair,(old,new),(points[prev],points[n])):
        t.verify_closure(target)
        native_channel(t,target)
        F.closure_catalogue(Path(target),digest['sourceSha256'],t.owner)
        if J.exists(p):root(t,p,target)
        else:check(not journal and (hold['releaseAuthorized'] or applied==prev),'missing routine root')
    if journal:
        d=P.load(journal)
        check(type(d['runtimeEpoch']) is int and d['runtimeEpoch']==1 and not hold['releaseAuthorized']
              and d['sourceProof']==hold['sourceProof'] and all(d[k]==hold[k] for k in ('old','new','sequence','generation'))
              and d['channel']==P.CHANNEL and d['productRelease']==t.local['id'],'foreign journal')
        P.exact(d,{'runtimeEpoch','old','new','generation','before','after','sequence','channel','preparedBootId','managed','productRelease','phase','sourceProof'})
        check(d['preparedBootId']==hold['bootId'] and type(d['sequence']) is int
              and U.sha(d['before'].encode())==hold['beforeSha256']
              and U.sha(d['after'].encode())==hold['afterSha256']
              and U.sha(json.dumps(d['managed']).encode())==hold['managedSha256'],'journal bytes')
        phase=d['phase']
        mode={'prepared':'before','activating':'mixed','committed':'after'}[phase]
        check((phase=='committed' and selected==new) or
              (phase in ('prepared','activating') and applied==prev and (selected==old or phase=='activating')),'phase')
        # Original recover() independently validates exact journal, locks,
        # managed files, prior links and source snapshots before mutation.
    elif applied==prev:
        check(boot==selected==old and not hold['releaseAuthorized'],'orphan')
        mode='before'
    else:
        check(prep and prep['sequence']==n and prep['target']==new and prep['preparedBootId']==hold['bootId'],'prepared')
        check(not hold['releaseAuthorized'] or boot==selected==new,'release authorization')
        check(selected==new or (boot==old and t.boot_fallback()),'rollback')
        # restore_rollback writes authenticated rows one at a time.
        # Only an actual fallback can resume this mixed source.
        mode='mixed' if selected==old else 'after'
    F.verify_tree(t.source,hold['sourceProof'],t.owner,mode)
    if mode!='mixed':
        target,value=(old,prev) if mode=='before' else (new,n)
        check(state(t,target)==points[value],'held source')

def require(t,key,cfg,fd):
    config=t.set_trust(key,cfg)
    check(config['schemaVersion']==4 and config['url']==ROOT and config['keySha256']==PIN,'runtime channel')
    j=J.Journal(t.state,t.owner,fd)
    plan,a,private=j.load_plan()
    args=dict(machine_hash=machine(),local=t.local,now=int(time.time()),min_index=config['minSequence'],
              min_edge=config['minEdgeSequence'],pin=PIN)
    pem=key.read_bytes()
    A.verify(plan,a,private,pem,**args)
    def read(name):return J.read(j.deposit/name,t.owner,J.LIMITS[name])
    raw=read('receipt.json')
    result=E.verify_commit(raw,J.read(j.marker,t.owner,4096),a,private,pem,**args)
    r=result['receipt']
    expected=A.receipt_from_confirmed(plan,boot_id=r['newBootId'],selected=r['newClosure'],booted=r['newClosure'],
                generation=r['confirmedGeneration'],when=r['confirmedAt'],confirmed=True)
    check(raw==read('confirmation.json')==M.canonical(expected),'confirmation mismatch')
    t.secure_state()
    for end,target,generation in [('previous',r['oldClosure'],r['priorGeneration']),('candidate',r['newClosure'],r['confirmedGeneration'])]:
        root(t,t.gcroots/('ayusos-project-epoch-1-'+end),target)
        t.verify_prior_link(generation,target)
    for stem,kind,limit in [('verified-index','index',131072),('verified','edge',131072),('update-sequence','applied',20),('prepared-system','prepared',131072)]:
        name=stem+'-stable-1.0-STABLE'+('' if kind=='applied' else '.json')
        value=J.read(t.state/name,t.owner,limit,optional=True)
        expected=plan['legacyPreparedSha256'] if kind=='prepared' else E.nullable_hash(private[kind])
        check(E.nullable_hash(value)==expected,'legacy snapshot mismatch')
    commit=M.canonical(dict(schema=1,kind='project-transaction-v1',epoch=1,transactionId=r['transactionId'],
        planSha256=M.sha(M.canonical(plan)),bridgeSha256=M.sha(a['bridge.json']),phase='committed'))
    archive=j.deposit/'runtime-commit'
    chain=Chain(t,j,key,result['seedIndex'],config['minSequence'],r['confirmedAt'])
    if not J.exists(archive) or (J.exists(t.journal) and J.read(t.journal,t.owner,8*1024*1024)==commit):
        check(J.read(t.journal,t.owner,4096)==commit and not J.exists(chain.pending),'missing project commit')
        check(J.read(t.index_cache,t.owner,131072)==result['seedIndex']
              and J.read(t.sequence,t.owner,20,optional=True)==result['seedApplied']
              and not any(J.exists(p) for p in (t.cache,t.prepared,t.hold,*t.root_pair)),'seed changed')
        check(t.boot_identity() and t.resolved(t.profile)==t.resolved(t.booted)==r['newClosure'],'handoff closure')
        check(Path(os.readlink(t.profile)).name=='system-'+r['confirmedGeneration']+'-link','handoff generation')
        t.verify_closure(r['newClosure'])
        native_channel(t,r['newClosure'])
        check(F.snapshot_digest(F.snapshot(t.source,t.owner))==r['stageAfterSha256'],'handoff snapshot')
        t.check_managed_path()
        check(state(t,r['newClosure'])==result['verified']['bridge']['newState'],'handoff source')
        J.put_identical(chain.head,encode(a['new-index.json'],a['new-index.sig'],r['acceptedAt']),t.owner,LIMIT)
        J.put_identical(chain.floor,F.sha(result['seedIndex']).encode(),t.owner,64)
        J.put_identical(archive,commit,t.owner,4096)
        t.journal.unlink()
        U.sync_dir(t.state)
    check(J.read(archive,t.owner,4096)==commit,'archived commit')
    chain.load()
    live(t,r,chain,config['minEdgeSequence'])
    t.epoch_chain=chain

