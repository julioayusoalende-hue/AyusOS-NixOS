import base64, json, time, unittest, subprocess, fcntl, copy
from unittest.mock import patch
from pathlib import Path
import test_hp_original as fixture
import channel_transaction as C
import rc4_policy as P
import hp_discovery_repair as R

class ChannelLab(unittest.TestCase):
    sign=fixture.RepairLab.sign
    select=fixture.RepairLab.select
    run_cmd=fixture.RepairLab.run_cmd
    def setUp(self):
        fixture.RepairLab.setUp(self)
        self.catalog=self.source/C.CATALOG
        self.catalog.parent.mkdir(parents=True)
        self.catalog.write_bytes(b'[]\n')
        self.obj=dict(schemaVersion=1,product=P.PRODUCT,channel=P.CHANNEL,commit=P.REPAIR_COMMIT,sequence=4,
          issuedAt=int(time.time())-1,expiresAt=int(time.time())+600,approved=True,action="repair-printing",
          lockSha256=R.sha(self.lock.read_bytes()),catalogSha256=R.sha(self.catalog.read_bytes()),files=[
              dict(path=P.PATH,before=P.ORIGINAL,after=P.REPAIRED,data=base64.b64encode(self.target.read_bytes()).decode())])
        self.sign()
        self.r=C.ChannelRepair(self.source,self.state,self.profile,self.booted,self.bootid,self.gcroots,
                       fixture_root=self.root,fixture_key_sha=R.sha(self.public.read_bytes()),runner=self.run_cmd)
        self.expected=R.sha(self.manifest.read_bytes())
    def fetch(self):return self.manifest.read_bytes(),self.sig.read_bytes()
    def prepare(self,consent=True,expected=None):return self.r.prepare_channel(self.fetch,self.public.read_bytes(),expected or self.expected,explicit_consent=consent)
    def test_prepare_and_deliberate_rollback(self):
        self.assertEqual(self.prepare(),'prepared-for-voluntary-boot')
        self.assertEqual(self.profile.resolve(),self.new)
        self.assertEqual(self.booted.resolve(),self.old)
        self.assertEqual(self.module.read_bytes(),self.target.read_bytes())
        self.assertEqual(self.r.authenticated_record()['phase'],'committed')
        self.select(1);self.bootid.write_text('20000000-1111-2222-3333-444444444444')
        self.assertEqual(self.r.restore_source_after_rollback(lambda:False),'cancelled')
        self.assertEqual(self.r.restore_source_after_rollback(lambda:True),'source-restored')
        self.assertEqual(self.module.read_bytes(),self.original)
        with self.assertRaises(ValueError):self.prepare()
    def test_cancel_before_any_fetch_or_build(self):
        self.assertEqual(self.r.prepare_channel(lambda:self.fail("fetch on cancel"),self.public.read_bytes(),self.expected,explicit_consent=False),"cancelled")
        self.assertEqual(self.commands,[])
        self.assertFalse(self.r.seen.exists())
    def test_changed_manifest_no_build(self):
        self.obj['sequence']+=1;self.sign()
        with self.assertRaises(ValueError):self.prepare()
        self.assertEqual(self.commands,[]);self.assertFalse(self.r.seen.exists())
    def test_local_edit_no_change(self):
        self.catalog.write_bytes(b'["jq"]\n')
        with self.assertRaises(ValueError):self.prepare()
        self.assertEqual(self.commands,[])
    def test_shared_lock(self):
        lock=self.state/'maintenance.lock'; lock.touch()
        with lock.open('r+') as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):self.prepare()
        self.assertEqual(self.commands,[])
    def test_signature_tamper(self):
        self.sig.write_bytes(b'wrong')
        with self.assertRaises((ValueError,subprocess.CalledProcessError)):self.prepare()
        self.assertEqual(self.commands,[])
    def test_boot_failure_rolls_back(self):
        self.failure='boot'
        with self.assertRaises(subprocess.CalledProcessError):self.prepare()
        self.assertEqual(self.profile.resolve(),self.old);self.assertEqual(self.module.read_bytes(),self.original)
        self.assertEqual(self.r.authenticated_record()['phase'],'restored')
    def test_hardware_edit_during_build(self):
        self.change='hardware'
        with self.assertRaises(ValueError):self.prepare()
        self.assertEqual(self.module.read_bytes(),self.original); self.assertEqual(self.profile.resolve(),self.old)
    def test_recovery_rejects_tamper(self):
        self.prepare()
        self.r.target.write_bytes(b'wrong')
        with self.assertRaises(ValueError):self.r.authenticated_record()

    def test_exact_snapshot_race_after_watermark(self):
        atomic=C.U.atomic
        def race(path,data,*args,**kwargs):
            result=atomic(path,data,*args,**kwargs)
            if path==self.r.seen:self.catalog.write_bytes(b'["unexpected"]\n')
            return result
        with patch.object(C.U,'atomic',side_effect=race),self.assertRaises(ValueError):self.prepare()
        self.assertEqual(self.commands,[])
        self.assertEqual(self.module.read_bytes(),self.original)
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertFalse(self.r.record.exists())
    def test_durable_pending_rejects_older_approved(self):
        prior=copy.deepcopy(self.obj)
        self.obj.update(sequence=5,approved=False,action='noop',files=[])
        self.sign()
        result=self.r.check_channel(self.fetch,self.public.read_bytes())
        self.assertEqual(result['status'],'pending')
        self.assertEqual(self.r.read_watermark()['sequence'],5)
        self.sign(prior)
        with self.assertRaises(ValueError):self.prepare(expected=R.sha(self.manifest.read_bytes()))
        self.assertEqual(self.commands,[])
        with self.assertRaises(ValueError):self.r.check_channel(self.fetch,self.public.read_bytes())
        self.assertEqual(json.loads(self.r.notice.read_bytes())['status'],'error')
    def test_check_newer_pending_after_prepare_recovery(self):
        self.prepare()
        self.obj.update(sequence=5,approved=False,action='noop',files=[])
        self.sign()
        result=self.r.check_channel(self.fetch,self.public.read_bytes())
        self.assertEqual(result['status'],'prepared')
        self.assertEqual(self.r.read_watermark()['sequence'],5)
        self.select(1);self.bootid.write_text('20000000-1111-2222-3333-444444444444')
        self.assertEqual(self.r.restore_source_after_rollback(lambda:True),'source-restored')
        self.assertEqual(self.r.read_watermark()['sequence'],5)
    def test_trailing_signature_rejected(self):
        self.sig.write_bytes(self.sig.read_bytes()+b'x')
        with self.assertRaises(ValueError):self.prepare()
        self.assertEqual(self.commands,[])
    def test_production_bootstrap_phase_requires_confirmed(self):
        # Exercise the production guard independently with root-owned fixture
        # semantics: no real system path access or external commands.
        self.r.fixture_root=None
        d=self.state/'rc4-testing-bootstrap';d.mkdir(mode=0o700)
        j=d/'transaction.json'
        record=dict(old='/nix/store/'+'a'*32+'-old',new='/nix/store/'+'b'*32+'-new',generation='1',
                    bootId='10000000-1111-2222-3333-444444444444',mode=0o644,holdState='active',
                    **{k:'a'*64 for k in ('originalSha256','targetSha256','unaffectedSha256','originalTreeSha256','targetTreeSha256','bootstrapManifestSha256')})
        for phase in ('committed','restored','authorized','activating'):
            R.atomic(j,R.json_bytes(dict(record,phase=phase)))
            with self.assertRaises(ValueError):self.r.require_bootstrap_confirmation()
        R.atomic(j,R.json_bytes(dict(record,phase='confirmed')))
        self.r.require_bootstrap_confirmation()
        R.atomic(j,b'{"phase":"confirmed"}')
        with self.assertRaises(ValueError):self.r.require_bootstrap_confirmation()
        R.atomic(j,b'{"phase":"confirmed","phase":"committed"}')
        with self.assertRaises(ValueError):self.r.require_bootstrap_confirmation()
    def test_cleanup_journal_release_states_and_malformed(self):
        d=self.state/'rc4-testing-bootstrap';d.mkdir(mode=0o700)
        j=d/'transaction.json'
        record=dict(old='/nix/store/'+'a'*32+'-old',new='/nix/store/'+'b'*32+'-new',generation='1',
                    bootId='10000000-1111-2222-3333-444444444444',mode=0o644,holdState='active',
                    **{k:'a'*64 for k in ('originalSha256','targetSha256','unaffectedSha256','originalTreeSha256','targetTreeSha256','bootstrapManifestSha256')})
        for phase in ('confirmed','restored','committed'):
            R.atomic(j,R.json_bytes(dict(record,phase=phase)))
            self.assertEqual(C.read_bootstrap_journal(j,owner=self.r.owner)['phase'],phase)
        R.atomic(j,b'{"phase":"confirmed"}')
        with self.assertRaises(ValueError):C.read_bootstrap_journal(j,owner=self.r.owner)
        R.atomic(j,R.json_bytes(dict(record,phase='confirmed')),0o644)
        with self.assertRaises(ValueError):C.read_bootstrap_journal(j,owner=self.r.owner)
    def test_preconfirmation_never_fetches_under_lock(self):
        # Use the actual production phase validator, retaining disposable
        # fixture source/profile semantics for the surrounding transaction.
        original=self.r.require_bootstrap_confirmation
        def actual_guard():
            fixture=self.r.fixture_root
            self.r.fixture_root=None
            try:return original()
            finally:self.r.fixture_root=fixture
        self.r.require_bootstrap_confirmation=actual_guard
        def forbidden():self.fail("fetch attempted before confirmation")
        d=self.state/'rc4-testing-bootstrap';j=d/'transaction.json'
        with self.assertRaises((ValueError,OSError)):
            self.r.check_channel(forbidden,self.public.read_bytes())
        with self.assertRaises((ValueError,OSError)):
            self.r.prepare_channel(forbidden,self.public.read_bytes(),self.expected,explicit_consent=True)
        d.mkdir(mode=0o700)
        record=dict(old='/nix/store/'+'a'*32+'-old',new='/nix/store/'+'b'*32+'-new',generation='1',
                    bootId='10000000-1111-2222-3333-444444444444',mode=0o644,holdState='active',
                    **{k:'a'*64 for k in ('originalSha256','targetSha256','unaffectedSha256','originalTreeSha256','targetTreeSha256','bootstrapManifestSha256')})
        cases=[R.json_bytes(dict(record,phase=x)) for x in ('authorized','committed','restored','activating')]+[b'{"phase":"confirmed"}',b'{"phase":"confirmed","phase":"committed"}']
        for raw in cases:
            R.atomic(j,raw)
            with self.assertRaises((ValueError,OSError)):
                self.r.check_channel(forbidden,self.public.read_bytes())
            with self.assertRaises((ValueError,OSError)):
                self.r.prepare_channel(forbidden,self.public.read_bytes(),self.expected,explicit_consent=True)
        self.assertEqual(self.commands,[])
        self.assertFalse(self.r.seen.exists())
        R.atomic(j,R.json_bytes(dict(record,phase='confirmed')))
        count=[]
        def fetch():
            count.append(1)
            # Guard and network call occur inside the actual shared flock.
            lock=self.state/'maintenance.lock'
            with lock.open('r+') as fd:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            return self.fetch()
        self.assertEqual(self.r.check_channel(fetch,self.public.read_bytes())['status'],'available')
        self.assertEqual(self.r.prepare_channel(fetch,self.public.read_bytes(),self.expected,explicit_consent=True),'prepared-for-voluntary-boot')
        self.assertEqual(len(count),2)
if __name__=="__main__":unittest.main(verbosity=2)
