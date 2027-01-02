"""Fresh indexed stable updates with exact historical edge bytes and offline gaps."""
import base64
import copy
import json
from pathlib import Path
import shutil
import subprocess
import time
import unittest
from unittest.mock import patch
import test_stable_files_transaction as B
import test_stable_transaction_fixture as T
import epoch_runtime as R
import project_journal as J
import stable_index as I
import stable_files as F
import stable_policy as P
import stable_update as S
import update_system as U

class StableIndex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):B.StableFiles.setUpClass.__func__(cls)
    @classmethod
    def tearDownClass(cls):B.StableFiles.tearDownClass.__func__(cls)
    select=T.StableTransactionFixture.select
    reboot=T.StableTransactionFixture.reboot
    run_cmd=T.StableTransactionFixture.run_cmd
    def setUp(self):
        B.StableFiles.setUp(self)
        self.cfg.update(schemaVersion=I.SCHEMA,minEdgeSequence=1)
        T.install_channel(self)
        now=int(time.time())
        self.first=copy.deepcopy(self.obj)
        self.first.update(issuedAt=now-3600,expiresAt=now-1800) # old edge no longer valid directly
        B.sign_evidence(self.first)
        first_raw=self.signed(self.first);first_sig=self.sig.read_bytes()
        self.second=copy.deepcopy(self.first);self.second.update(sequence=3,commit='d'*40)
        text=self.new_raw.replace(b'AnimationDuration=120',b'AnimationDuration=130')
        target=json.loads((self.new/'etc'/F.CATALOG).read_bytes())
        target['config/kwinrc']=F.sha(text)
        self.second['source']=dict(previousSha256=self.first['source']['sha256'],sha256=F.sha(F.canonical(target)),
                                  files=[dict(path='config/kwinrc',beforeSha256=F.sha(self.new_raw),afterSha256=F.sha(text),data=base64.b64encode(text).decode())])
        B.sign_evidence(self.second)
        second_raw=self.signed(self.second);second_sig=self.sig.read_bytes()
        self.third=self.root/'third'
        shutil.copytree(self.new,self.third);(self.third/'etc'/F.CATALOG).write_bytes(F.canonical(target))
        (self.root/'system-3-link').symlink_to(self.third)
        self.third_raw=text
        wrap=lambda raw,sig:dict(approvedAt=now-2000,manifest=base64.b64encode(raw).decode(),signature=base64.b64encode(sig).decode())
        self.index=dict(schemaVersion=I.SCHEMA,product=P.PRODUCT,productRelease=self.local['id'],channel=P.CHANNEL,
                        sequence=100,issuedAt=now-30,expiresAt=now+3600,baseSequence=1,headSequence=3,
                        base=I.edge_states(self.first)[0],head=I.edge_states(self.second)[1],
                        edges=[wrap(first_raw,first_sig),wrap(second_raw,second_sig)],major=None)

        # Start at the post-confirmation boundary, without simulating a
        # project receipt. Verify a real signed genesis and reload the
        # durable Chain before every coordinator invocation.
        journal=self.enterContext(J.maintenance(self.state,self.tx.owner))
        journal.deposit.mkdir(mode=0o700)
        genesis=dict(self.index,sequence=99,headSequence=1,head=self.index['base'],edges=[])
        raw=self.signed(genesis)
        sig=self.sig.read_bytes()
        verified=I.verify(raw,sig,self.key,self.local,state_dir=self.state)[0]
        applied=int(self.tx.sequence.read_text())
        self.assertEqual(verified['baseSequence'],applied)
        minimum=self.cfg['minSequence']
        self.seed=F.canonical(I.watermark(verified,raw,None,self.local,minimum,now,applied=applied))
        self.chain=R.Chain(self.tx,journal,self.key,self.seed,minimum,now)
        self.tx.epoch_chain=self.chain
        U.atomic(self.tx.index_cache,self.seed)
        U.atomic(self.chain.head,R.encode(raw,sig,now))
        U.atomic(self.chain.floor,F.sha(self.seed).encode())
        self.chain.load()

    def assert_seed_unchanged(self):
        self.assertEqual(self.tx.index_cache.read_bytes(),self.seed)
        self.assertFalse(self.chain.pending.exists())
        self.chain.load()
        self.assertEqual(self.chain.mark,json.loads(self.seed))

    def verify_index(self,obj):
        raw=self.signed(obj)
        return I.verify(raw,self.sig.read_bytes(),self.key,self.local,state_dir=self.state)

    def receive_index(self,obj=None,**kwargs):
        self.chain.load()
        raw=self.signed(self.index if obj is None else obj);sig=self.sig.read_bytes()
        def download(url):
            self.assertEqual(url,self.cfg['url']+'/epochs/1')
            return raw,sig
        return S.check_once(self.tx,self.key,T.b(self.cfg),download=download,prefetch=lambda *args:None,**kwargs)

    def test_missing_genesis_rejected_before_download(self):
        self.tx.index_cache.unlink()
        with self.assertRaisesRegex(ValueError,'índice inicial'):
            S.check_once(self.tx,self.key,T.b(self.cfg),download=lambda _:self.fail('unexpected download'))

    def test_wrong_closure_channel_or_key_rejected_before_boot(self):
        etc=self.new/'etc/ayusos'
        pem=etc/'stable-update-public.pem'
        cfg=etc/'stable-channel.json'
        other=subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:2048'],
                             capture_output=True,check=True).stdout
        pub=subprocess.run(['openssl','pkey','-pubout'],input=other,capture_output=True,check=True).stdout
        self.assertNotEqual(pub,self.key.read_bytes())
        for path,data in ((pem,pub),(cfg,T.b(dict(self.cfg,url='https://other.invalid/stable')))):
            with self.subTest(file=path.name):
                original=path.read_bytes()
                path.write_bytes(data)
                with self.assertRaisesRegex(ValueError,'closure channel'):
                    self.receive_index()
                path.write_bytes(original)
                self.assertEqual(self.profile.resolve(),self.old)
                self.assertEqual(self.tx.sequence.read_text(),'1')
                self.assertFalse(self.tx.hold.exists())
                self.assertFalse(self.tx.journal.exists())
                self.assertFalse(any(cmd[:2]==['nixos-rebuild','boot'] for cmd in self.commands))
        self.assertEqual(self.receive_index(),'prepared-for-boot')

    def test_signed_checkpoint_tamper_refused(self):
        self.assertEqual(self.receive_index(check_only=True),'available')
        data=json.loads(self.chain.head.read_bytes())
        data['signature']=base64.b64encode(bytes(I.signature_size(self.key))).decode()
        U.atomic(self.chain.head,F.canonical(data))
        with self.assertRaises(subprocess.CalledProcessError):
            self.receive_index()
        self.assertFalse(self.tx.hold.exists())
    def test_expired_edge_authorized_only_by_fresh_index_and_two_boots(self):
        old=I.decode(self.index['edges'][0]['manifest'],U.MAX_MANIFEST)
        sig=self.root/'old-edge.sig';sig.write_bytes(I.decode(self.index['edges'][0]['signature'],U.MAX_SIGNATURE))
        with self.assertRaises(ValueError):P.verify(old,sig,self.key,self.local)
        lock_before=self.tx.lock.read_bytes()
        self.assertEqual(self.receive_index(),'prepared-for-boot')
        self.assertEqual(self.tx.lock.read_bytes(),lock_before) # same pin not reformatted
        self.assertEqual((self.source/'ayusos/config/kwinrc').read_bytes(),self.new_raw)
        self.assertEqual(self.tx.sequence.read_text(),'2')
        self.assertEqual(self.receive_index(),'prepared-for-boot') # don't fetch/stack edge3
        self.reboot(self.new)
        self.assertEqual(self.receive_index(),'confirm-needed')
        self.tx.confirm_booted(self.key,T.b(self.cfg))
        self.assertFalse(self.tx.hold.exists())
        original_run=self.run_cmd
        def second_run(args,**kw):
            if args[:2]==['nixos-rebuild','build']:
                self.commands.append(args);(Path(kw['cwd'])/'result').symlink_to(self.third)
                return subprocess.CompletedProcess(args,0)
            if args[:2]==['nixos-rebuild','boot']:
                self.commands.append(args);self.select(3);return subprocess.CompletedProcess(args,0)
            return original_run(args,**kw)
        fresh=dict(self.index,sequence=101)
        with patch.object(U.subprocess,'run',side_effect=second_run):
            self.assertEqual(self.receive_index(fresh),'prepared-for-boot')
        self.assertEqual(self.tx.sequence.read_text(),'3')
        self.assertEqual((self.source/'ayusos/config/kwinrc').read_bytes(),self.third_raw)
        self.assertEqual(self.booted.resolve(),self.new)
        self.booted.unlink();self.booted.symlink_to(self.third);self.bootid.write_text('30000000-1111-2222-3333-444444444444')
        self.tx.confirm_booted(self.key,T.b(self.cfg))
        self.assertEqual(self.receive_index(fresh),'current')
        self.assertFalse(self.tx.hold.exists())
    def test_expired_index_no_index_watermark_or_build(self):
        bad=dict(self.index,expiresAt=self.index['issuedAt']+1)
        with self.assertRaises(ValueError):self.receive_index(bad)
        self.assert_seed_unchanged()
        self.assertFalse(self.tx.hold.exists())
    def test_index_replay_reuse_and_edge_mutation(self):
        self.assertEqual(self.receive_index(check_only=True),'available')
        old=self.tx.index_cache.read_bytes();edge=self.tx.cache.read_bytes()
        for bad in (dict(self.index,sequence=99),dict(self.index,expiresAt=self.index['expiresAt']+1)):
            with self.assertRaises(ValueError):self.receive_index(bad,check_only=True)
        self.assertEqual(self.tx.index_cache.read_bytes(),old);self.assertEqual(self.tx.cache.read_bytes(),edge)
        bad=copy.deepcopy(self.index);bad['sequence']=101
        bad['edges'][0]['manifest']=base64.b64encode(I.decode(bad['edges'][0]['manifest'],U.MAX_MANIFEST)+b' ').decode()
        with self.assertRaises(subprocess.CalledProcessError):self.receive_index(bad)
        self.assertEqual(self.tx.index_cache.read_bytes(),old)
    def test_empty_current_and_no_forward_path_fail_closed(self):
        empty=dict(self.index,edges=[],head=self.index['base'],headSequence=self.index['baseSequence'])
        self.assertEqual(self.receive_index(empty),'current')
        self.assertFalse(self.tx.hold.exists())
        no_path=dict(self.index,sequence=101,edges=[],base=self.index['head'],baseSequence=self.index['headSequence'])
        with self.assertRaises(ValueError):self.receive_index(no_path)
        self.assertFalse(self.tx.hold.exists());self.assertEqual(F.snapshot(self.source,self.tx.owner),self.original)
    def test_initial_index_no_exact_base_fails_closed(self):
        no_path=dict(self.index,edges=[],base=self.index['head'],baseSequence=self.index['headSequence'])
        with self.assertRaisesRegex(ValueError,'No hay ruta'):
            I.choose(self.verify_index(no_path),self.index['base'],1,self.cfg['minEdgeSequence'])
        with self.assertRaisesRegex(ValueError,'continuidad autenticada'):
            self.receive_index(no_path)
        self.assert_seed_unchanged()
        self.assertFalse(self.tx.hold.exists());self.assertEqual(F.snapshot(self.source,self.tx.owner),self.original)
        # The full signed prefix remains acceptable after rejection.
        self.assertEqual(self.receive_index(dict(self.index,sequence=101),check_only=True),'available')
        self.assertFalse(self.tx.hold.exists())
        self.assertEqual(json.loads(self.tx.index_cache.read_bytes())['sequence'],101)
    def test_trailing_signature_bytes_rejected_and_known_moduli(self):
        self.assertEqual(I.signature_size(self.key),256)
        self.assertEqual(I.signature_size(B.REPO/'config/stable-public.pem'),384)
        raw=self.signed(self.index);sig=self.sig.read_bytes()
        with self.assertRaisesRegex(ValueError,'Tamaño exacto'):
            I.verify(raw,sig+b'x',self.key,self.local,state_dir=self.state)
        bad=copy.deepcopy(self.index)
        row=bad['edges'][0];row['signature']=base64.b64encode(I.decode(row['signature'],U.MAX_SIGNATURE)+b'x').decode()
        with self.assertRaisesRegex(ValueError,'Tamaño exacto'):self.receive_index(bad)
        self.assert_seed_unchanged()
    def test_trimmed_history_retains_known_edges_and_accepts_exact_restoration(self):
        self.assertEqual(self.receive_index(check_only=True),'available')
        trimmed=dict(self.index,sequence=101,base=I.edge_states(self.second)[0],baseSequence=2,edges=self.index['edges'][1:])
        with self.assertRaisesRegex(ValueError,'No hay ruta'):
            I.choose(self.verify_index(trimmed),self.index['base'],1,self.cfg['minEdgeSequence'])
        # The generic watermark can merge a trimmed history. Epoch 1
        # requires the complete signed prefix and preserves the last head.
        prior=self.tx.index_cache.read_bytes()
        merged=I.watermark(trimmed,T.b(trimmed),json.loads(prior),self.local,1,int(time.time()),applied=1)
        self.assertEqual(merged['knownHistory'],json.loads(prior)['knownHistory'])
        with self.assertRaisesRegex(ValueError,'epoch prefix'):self.receive_index(trimmed)
        self.assertEqual(self.tx.index_cache.read_bytes(),prior)
        known=json.loads(self.tx.index_cache.read_bytes())['knownHistory'];self.assertEqual(len(known),3)
        bad=copy.deepcopy(self.index);bad['sequence']=102;bad['edges'][0]['approvedAt']+=1
        with self.assertRaisesRegex(ValueError,'reescrito'):self.receive_index(bad)
        self.assertEqual(self.receive_index(dict(self.index,sequence=103),check_only=True),'available')
        self.assertEqual(json.loads(self.tx.index_cache.read_bytes())['knownHistory'],known)
    def test_fresh_new_index_cannot_rewrite_or_regress_retained_history(self):
        self.assertEqual(self.receive_index(check_only=True),'available')
        watermark=self.tx.index_cache.read_bytes()
        modified=copy.deepcopy(self.index);modified['sequence']=101
        modified['edges'][0]['approvedAt']+=1  # still in original validity interval
        with self.assertRaisesRegex(ValueError,'reescrito'):self.receive_index(modified,check_only=True)
        regressed=dict(self.index,sequence=102,edges=[],head=self.index['base'],headSequence=self.index['baseSequence'])
        with self.assertRaisesRegex(ValueError,'retrocedido'):self.receive_index(regressed,check_only=True)
        self.assertEqual(self.tx.index_cache.read_bytes(),watermark)
    def test_indexed_deliberate_rollback_restores_source_without_replay(self):
        self.assertEqual(self.receive_index(),'prepared-for-boot')
        index_before=self.tx.index_cache.read_bytes()
        self.reboot(self.old);self.select(1)
        self.tx.restore_rollback(self.key,T.b(self.cfg))
        self.assertEqual(F.snapshot(self.source,self.tx.owner),self.original)
        self.assertEqual(self.tx.index_cache.read_bytes(),index_before)
        self.assertEqual(self.tx.sequence.read_text(),'2')
        self.assertTrue(all(root.is_symlink() for root in self.tx.root_pair))
        self.assertEqual(self.receive_index(),'rollback-held')
    def test_wrong_approved_time_non_linear_chain_and_wrong_head(self):
        for mutate in (lambda x:x['edges'][0].update(approvedAt=x['issuedAt']+1),
                       lambda x:x['edges'][0].update(approvedAt=x['issuedAt']),
                       lambda x:x['edges'].reverse(),
                       lambda x:x.update(headSequence=9),
                       lambda x:x['edges'].append(x['edges'][0])):
            bad=copy.deepcopy(self.index);mutate(bad)
            with self.assertRaises(ValueError):self.receive_index(bad)
            self.assert_seed_unchanged()
    def test_held_index_watermark_tamper_prevents_confirmation(self):
        self.assertEqual(self.receive_index(),'prepared-for-boot')
        self.reboot(self.new)
        keep=self.tx.index_cache.read_bytes();seen=json.loads(keep);seen['sha256']='0'*64
        self.tx.index_cache.write_bytes(F.canonical(seen))
        with self.assertRaises(ValueError):self.tx.confirm_booted(self.key,T.b(self.cfg))
        self.assertTrue(all(p.is_symlink() for p in self.tx.root_pair))
        self.tx.index_cache.write_bytes(keep)
        self.tx.confirm_booted(self.key,T.b(self.cfg))
    def test_major_notice_does_not_consume_routine_edge_watermark(self):
        major={k:v for k,v in self.first.items() if k in P.BASE_FIELDS}
        major.update(approved=False,sequence=1000,transition=dict(kind='major',fromNixos='26.11',toNixos='27.05'))
        raw=self.signed(major);signature=self.sig.read_bytes()
        signed=dict(approvedAt=self.index['edges'][0]['approvedAt'],manifest=base64.b64encode(raw).decode(),signature=base64.b64encode(signature).decode())
        empty=dict(self.index,edges=[],head=self.index['base'],headSequence=self.index['baseSequence'],major=signed)
        self.assertEqual(self.receive_index(empty),'major-review-required')
        self.assertFalse(self.tx.cache.exists())
        with_major=dict(self.index,sequence=101,major=signed)
        self.assertEqual(self.receive_index(with_major,check_only=True),'available')
        self.assertEqual(json.loads(self.tx.cache.read_bytes())['sequence'],2)
    def test_approved_at_before_edge_validity_rejected(self):
        bad=copy.deepcopy(self.index);bad['edges'][0]['approvedAt']=self.first['issuedAt']-1
        with self.assertRaises(ValueError):self.receive_index(bad)
    def test_bounded_index_refuses_overflow_without_watermark(self):
        too_many=dict(self.index,edges=self.index['edges']*(I.MAX_EDGES//2+1))
        with self.assertRaisesRegex(ValueError,'demasiado grande'):self.receive_index(too_many)
        self.assert_seed_unchanged()
        self.assertEqual(F.snapshot(self.source,self.tx.owner),self.original)
    def test_bounded_known_history_only_trims_applied_prefix(self):
        def row(n,base=False):
            state={key:F.sha((key+str(n)).encode()) for key in I.STATE_FIELDS}
            return dict(sequence=n,state=state,edgeSha256=None if base else F.sha(str(n).encode()))
        prior=[row(n,n==0) for n in range(I.MAX_KNOWN_HISTORY)]
        chain=[row(I.MAX_KNOWN_HISTORY-1,True),row(I.MAX_KNOWN_HISTORY)]
        with self.assertRaisesRegex(ValueError,'transición compatible'):I.merge_history(prior,chain,0)
        merged=I.merge_history(prior,chain,1)
        self.assertEqual(len(merged),I.MAX_KNOWN_HISTORY)
        self.assertEqual(merged[0]['sequence'],1);self.assertIsNone(merged[0]['edgeSha256'])
        self.assertEqual(merged[-1]['sequence'],I.MAX_KNOWN_HISTORY)
    def test_expired_index_after_prepared_does_not_block_recovery(self):
        self.assertEqual(self.receive_index(),'prepared-for-boot')
        self.reboot(self.new)
        future=self.index['expiresAt']+1
        with patch.object(time,'time',return_value=future):
            self.tx.confirm_booted(self.key,T.b(self.cfg))
        self.assertFalse(self.tx.hold.exists())
    def test_manual_approval_digest_stale_cannot_apply(self):
        self.assertEqual(self.receive_index(check_only=True),'available')
        self.assertTrue(self.tx.manual_allowed)
        with self.assertRaises(ValueError):self.receive_index(explicit_digest='0'*64)
        self.assertFalse(self.tx.hold.exists())
        first_raw=I.decode(self.index['edges'][0]['manifest'],U.MAX_MANIFEST)
        self.assertEqual(self.receive_index(explicit_digest=F.sha(first_raw)),'prepared-for-boot')
if __name__=='__main__':unittest.main()
