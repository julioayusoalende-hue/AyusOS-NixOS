import os,tempfile,unittest,subprocess,base64,json
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
import test_project_plan as T
import test_public_bridge as B
from test_public_bridge import NOW
import stable_update as S
import epoch_runtime as R
A,E,J,M,I,P,F,U=R.A,R.E,R.J,R.M,R.I,R.P,R.F,R.U
def b(x):return base64.b64encode(x).decode()
class Runtime(unittest.TestCase):
 @classmethod
 def setUpClass(cls):T.Plan.setUpClass.__func__(cls)
 @classmethod
 def tearDownClass(cls):T.Plan.tearDownClass.__func__(cls)
 def setUp(self):
    T.Plan.setUp(self)
    bridge,a,records=B.PublicBridgeTests.edge_bundle(self)
    raw,sig=self.signed(bridge)
    self.artifacts.update({'bridge.json':raw,'bridge.sig':sig,'migration.json':a['migration_raw'],
        'migration.sig':a['migration_sig'],'archive.zip':a['archive'],'old-index.json':a['old_index'],
        'old-index.sig':a['old_signature'],'new-index.json':a['new_index'],'new-index.sig':a['new_signature']})
    rec=records(NOW-20)
    private=dict(index=rec['local_index_raw'],edge=rec['local_edge_raw'],applied=b'8')
    self.gen=P.load(a['new_index'])
    seed=F.canonical(I.watermark(self.gen,a['new_index'],None,a['local'],1,NOW))
    plan=self.plan
    plan.update(oldState=a['local_state'],artifactHashes={k:F.sha(v) for k,v in self.artifacts.items()},
        privateSnapshots={k:F.sha(v) for k,v in private.items()},seedIndexSha256=F.sha(seed),seedAppliedSha256=F.sha(b'8'))
    receipt=T.Plan.confirm(self)
    st=self.st=ExitStack();self.addCleanup(st.close)
    d=self.d=Path(st.enter_context(tempfile.TemporaryDirectory())).resolve()
    self.pub=d/'public';self.pub.write_bytes(self.pem)
    cfg=dict(schemaVersion=4,product='AyusOS-NixOS',productRelease='1.0-STABLE',nixosRelease='26.11',
        channel='STABLE',url=R.ROOT,keySha256=self.pin,minSequence=1,autoApply=True,minEdgeSequence=1)
    self.cfg=F.canonical(cfg)
    st.enter_context(patch.object(R,'PIN',self.pin))
    st.enter_context(patch.object(R,'machine',return_value=self.machine))
    st.enter_context(patch.object(R.time,'time',return_value=NOW+40))
    j=self.j=st.enter_context(J.maintenance(d,os.geteuid()))
    st.enter_context(patch.object(R,'native_channel',return_value=None))
    for k,name in [('index','verified-index-stable-1.0-STABLE.json'),('edge','verified-stable-1.0-STABLE.json'),('applied','update-sequence-stable-1.0-STABLE')]:
        U.atomic(d/name,private[k])
    gc=d/'gc';gc.mkdir()
    self.old=plan['newClosure'];self.new='/nix/store/'+'c'*32+'-next'
    for end,target in [('previous',plan['oldClosure']),('candidate',self.old)]:
        (gc/('ayusos-project-epoch-1-'+end)).symlink_to(target)
    (d/'system-2-link').symlink_to(self.old);(d/'system').symlink_to('system-2-link')
    (d/'boot').symlink_to(self.old);(d/'id').write_text(receipt['newBootId'])
    t=self.t=S.StableTransaction(d/'src',d,d/'system',d/'boot',d/'id',a['local'],gcroots=gc,fixture_root=d)
    # Map synthetic store names to local fixtures only. No activation.
    def resolve(p):
        if p.is_symlink() and str(p.readlink()).startswith('/nix/store/'):return str(p.readlink())
        if p==t.profile:return resolve(d/p.readlink())
        return U.Update.resolved(p)
    t.resolved=resolve;t.verify_closure=lambda p:None;t.verify_prior_link=lambda *a:None
    U.atomic(t.index_cache,seed);U.atomic(t.sequence,b'8')
    for name,data in self.new_files().items():
        p=t.source/'ayusos'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    t.managed.write_bytes(b'[]\n')
    cat={n:F.sha(v) for n,v in self.new_files().items() if n.startswith('scripts/')}
    actual=d/'closure';p=actual/'etc'/F.CATALOG;p.parent.mkdir(parents=True);p.write_bytes(F.canonical(cat))
    orig=F.catalogue;closure=F.closure_catalogue
    st.enter_context(patch.object(F,'catalogue',lambda root,c,o:orig(root,actual,o)))
    st.enter_context(patch.object(F,'closure_catalogue',lambda c,h,o:closure(actual,h,o)))
    edge=P.load(base64.b64decode(P.load(a['old_index'])['edges'][0]['manifest']))
    edge['previous']=edge['nixpkgs'];edge['nixpkgs']=dict(edge['previous'],rev='c'*40,lastModified=3)
    t.lock.write_bytes(F.canonical(dict(nodes=dict(nixpkgs=dict(locked=edge['previous'])))))
    edge['sequence']=9
    edge['source']=dict(previousSha256=self.gen['base']['sourceSha256'],sha256=self.gen['base']['sourceSha256'],files=[])
    digest=F.sha(F.canonical({k:edge[k] for k in ('productRelease','commit','previous','nixpkgs','managed','source')}))
    for v in edge['validation'].values():
        v['candidateSha256']=digest
        for q in v['tests'].values():q['candidateSha256']=digest
    er,es=self.signed(edge)
    self.index=dict(self.gen,sequence=22,headSequence=9,head=I.edge_states(edge)[1],
        edges=[dict(approvedAt=NOW-2000,manifest=b(er),signature=b(es))])
    self.pair=self.signed(self.index)
    plan['stageProof']['after']=F.snapshot_digest(F.snapshot(t.source,t.owner))
    receipt=T.Plan.confirm(self)
    j.store_plan(plan,self.artifacts,private);j.arm(plan)
    for x,y in zip(J.PHASES,J.PHASES[1:]):j.advance(plan,x,y)
    for name in ['receipt.json','confirmation.json']:U.atomic(j.deposit/name,F.canonical(receipt))

 def new_files(self):
    return {'scripts/control.py':b'new reviewed control centre','scripts/update.py':b'new reviewed code',
        'config/stable-source-paths.json':F.canonical(['scripts/control.py','scripts/update.py'])}
 def guard(self):R.require(self.t,self.pub,self.cfg,self.j.fd)
 def runcheck(self,pair=None,auto=False):
    self.guard()
    def download(url):
        self.assertEqual(url,R.ROOT+'/epochs/1')
        return pair or self.pair
    with patch.object(U,'on_ac_power',return_value=True):
        return S.check_once(self.t,self.pub,self.cfg,download=download,check_only=not auto,prefetch=lambda *a:None)
 def test_first(self):
    self.assertEqual(self.runcheck(),'available')
    self.guard()
    self.assertEqual(self.t.read_index_watermark()['sequence'],22)
    self.assertTrue(self.j.marker.exists())
    self.assertFalse(self.j.journal.exists())
    with patch.object(R.time,'time',return_value=NOW+86400):self.guard()
 def test_pair_restore(self):
    self.guard()
    head=self.j.deposit/'runtime-head'
    old=head.read_bytes();seed=self.t.index_cache.read_bytes()
    self.runcheck()
    U.atomic(head,old);U.atomic(self.t.index_cache,seed)
    with self.assertRaisesRegex(ValueError,'checkpoint mismatch'):self.guard()
 def test_handoff_failures(self):
    with patch.object(R,'machine',return_value='1'*64),self.assertRaises(ValueError):self.guard()
    with patch.object(R,'native_channel',side_effect=ValueError),self.assertRaises(ValueError):self.guard()
    self.assertTrue(self.j.journal.exists())
    self.guard()
    with patch.object(R,'machine',return_value='1'*64),self.assertRaises(ValueError):self.guard()
 def test_replay(self):
    seed=self.t.index_cache.read_bytes()
    self.runcheck()
    for bad in (self.gen,dict(self.index,issuedAt=NOW-31),dict(self.gen,sequence=23),dict(self.gen,sequence=23,channel='TESTING')):
        with self.assertRaises(ValueError):self.runcheck(self.signed(bad))
    with self.assertRaises(subprocess.CalledProcessError):self.runcheck((self.pair[0],bytes(256)))
    U.atomic(self.t.index_cache,seed)
    with self.assertRaises(ValueError):self.guard()
 def test_recovery(self):
    replace=os.replace
    def fail(p,q):
        if Path(q).name=='runtime-head':raise OSError('power loss')
        replace(p,q)
    self.guard()
    with patch.object(os,'replace',fail),self.assertRaises(OSError):self.runcheck()
    self.guard()
    self.assertEqual(self.t.read_index_watermark()['sequence'],22)
    self.assertEqual(self.runcheck(),'available')
 def test_changes(self):
    self.runcheck()
    for path in [self.j.marker,self.j.deposit/'receipt.json',self.j.deposit/'confirmation.json',self.j.deposit/'runtime-head',
                 self.j.deposit/'bridge.sig',self.t.sequence,self.t.managed,self.t.source/'ayusos/scripts/control.py']:
        before=path.read_bytes();path.write_bytes(b'{}')
        with self.assertRaises((ValueError,KeyError,subprocess.CalledProcessError),msg=str(path)):self.guard()
        path.write_bytes(before)
    self.guard()
 def test_entry(self):
    import sys,types,io
    from contextlib import redirect_stdout
    t=self.t
    for name,data in [('release-identity.json',F.canonical(t.local)),('stable-channel.json',self.cfg),('stable-update-public.pem',self.pem)]:
        (self.d/name).write_bytes(data)
    def redirect(p):
        return {'/etc/ayusos':self.d,'/var/lib/ayusos':self.d,'/etc/ayusos/live':self.d/'live'}.get(p,Path(p))
    # Reuse the same locked descriptor in the temporary CLI harness.
    lockfd=os.dup(self.j.fd)
    orig_open=os.open
    def opened(p,*args,**kwargs):
        if p==self.d/'maintenance.lock':return lockfd
        return orig_open(p,*args,**kwargs)
    orig_fstat=os.fstat
    def meta(fd):
        if fd==lockfd:return types.SimpleNamespace(st_mode=0o100600,st_uid=0,st_dev=orig_fstat(fd).st_dev,st_ino=orig_fstat(fd).st_ino)
        return orig_fstat(fd)
    out=io.StringIO()
    with patch.object(sys,'argv',['stable','--check-only']),patch.object(S,'Path',side_effect=redirect),patch.object(S,'StableTransaction',return_value=t),patch.object(os,'geteuid',return_value=0),patch.object(os,'open',opened),patch.object(os,'fstat',meta),patch.object(U,'fetch',side_effect=self.pair) as fetch,patch.object(U,'on_ac_power',return_value=True),redirect_stdout(out):
        S.main()
    self.assertEqual(out.getvalue().strip(),'available')
    self.assertEqual([c.args[:2] for c in fetch.call_args_list],[(R.ROOT+'/epochs/1',n) for n in ('index.json','index.sig')])
    self.assertEqual(P.load(t.notice.read_bytes())['status'],'available')
 def test_rollback(self):
    self.protected(True)
 def test_protected(self):
    self.protected(False)
 def protected(self,rollback):
    t=self.t
    def stage(tx,candidate,n,**kw):
        tx.protect(self.old,self.new,'2')
        self.data=dict(old=self.old,new=self.new,generation='2',sequence=n,channel=P.CHANNEL,
            before=kw['expected'],after=candidate,managed=list(kw['managed']),preparedBootId=t.boot_identity(),**tx.extra_journal_fields())
    with patch.object(U.Update,'apply',stage):self.runcheck(auto=True)
    self.guard()
    for phase in ['prepared','activating']:
        t.save(self.data,phase);self.guard()
    t.lock.write_text(self.data['after'])
    (self.d/'system-3-link').symlink_to(self.new)
    t.profile.unlink();t.profile.symlink_to('system-3-link')
    t.save(self.data,'committed');self.guard()
    resolve=Path.resolve
    with patch.object(Path,"resolve",lambda p,*a,**kw:Path(self.new) if p==t.profile else resolve(p,*a,**kw)):t.recover()
    self.guard()
    self.assertEqual(self.runcheck(),'prepared-for-boot')
    if rollback:
        t.profile.unlink();t.profile.symlink_to('system-2-link')
        (self.d/'id').write_text('33333333-3333-3333-3333-333333333333')
        self.guard();t.restore_rollback(self.pub,self.cfg);self.guard()
        self.assertEqual(t.sequence.read_bytes(),b'9')
        self.assertEqual(self.runcheck(),'rollback-held')
        return
    t.booted.unlink();t.booted.symlink_to(self.new)
    (self.d/'id').write_text('33333333-3333-3333-3333-333333333333')
    self.assertEqual(self.runcheck(),'confirm-needed')
    saved=t.hold.read_bytes();h=P.load(saved);h['sequence']=10;U.atomic(t.hold,F.canonical(h))
    with self.assertRaises(ValueError):self.guard()
    U.atomic(t.hold,saved)
    self.guard();t.confirm_booted(self.pub,self.cfg);self.guard()
    self.assertFalse(t.hold.exists())
    self.assertTrue(self.j.marker.exists())
    self.assertEqual(self.runcheck(),'current')
if __name__=='__main__':unittest.main(verbosity=2)

