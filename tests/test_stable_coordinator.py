"""Use actual candidate coordinator and transaction engine; synthetic OS only."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_stable_transaction_fixture as F
from test_epoch_cli_stdout import EpochCliStdout  # include CLI status contract in normal flake gate
from test_cleanup_plan import Plan
from test_guarded_cleanup import Guard
import stable_policy as P
import stable_update as S
import update_notifications as N
import update_system as U

class StableCoordinator(F.StableTransactionFixture):
    def setUp(self):
        super().setUp()
        gcroots=self.root/"gcroots"; gcroots.mkdir()
        tx=S.StableTransaction(self.source,self.state,self.profile,self.booted,self.bootid,self.local,gcroots=gcroots,fixture_root=self.root)
        self.tx=tx
        F.install_channel(self)
        (self.old/'bin').mkdir()
        rollback=self.old/'bin/switch-to-configuration'
        rollback.write_text('#!/bin/sh\nexit 0\n'); rollback.chmod(0o755)
        self.tx.sequence.write_text('1')
        self.tx.sequence.chmod(0o600)

    def receive(self,obj=None,*,reject_target=False):
        obj=self.obj if obj is None else obj
        raw=self.signed(obj)
        signature=self.sig.read_bytes()
        def prefetch(pin, expected):
            src=self.root/'source-proof'; src.mkdir(exist_ok=True)
            (src/'.version').write_text('27.05' if reject_target else '26.11')
            P.verify_prefetched_release(dict(hash=pin['narHash'],storePath=str(src)),src,expected,pin)
        # Existing tests expect no commands in non-preparation scenarios.
        # The real coordinator calls systemd-ac-power once; make its returned
        # state synthetic, while the actual transaction calls are recorded.
        return S.check_once(self.tx,self.key,F.b(self.cfg),download=lambda _: (raw,signature),
                            prefetch=prefetch)

    def test_existing_rc3_and_rc4_entry_unchanged(self):
        with self.assertRaises(ValueError):
            U.Update(channel=P.CHANNEL)
        with patch.object(S.Path,'exists',return_value=False),patch.object(S.Path,'is_file',return_value=False),patch.object(S.os,'geteuid',return_value=0):
            with self.assertRaises(SystemExit): S.main()

    def test_durable_journal_requires_exact_release_and_prior_link(self):
        atomic=U.atomic
        def fail_prepared(path,data,*args,**kw):
            if path==self.tx.prepared:
                raise RuntimeError('simulated power cut')
            return atomic(path,data,*args,**kw)
        with patch.object(U,'atomic',side_effect=fail_prepared),self.assertRaises(RuntimeError):
            self.receive()
        data=json.loads(self.tx.journal.read_bytes())
        self.assertEqual(data['productRelease'],self.local['id'])
        old=self.tx.journal.read_bytes()
        foreign=dict(data,productRelease='9.0-STABLE')
        self.tx.journal.write_bytes(F.b(foreign))
        with self.assertRaises(ValueError): self.tx.recover()
        self.assertEqual(json.loads(self.tx.journal.read_bytes()),foreign)
        self.tx.journal.write_bytes(old)
        prior=self.root/'system-1-link'
        prior.unlink()
        with self.assertRaises(ValueError): self.tx.recover()
        self.assertEqual(self.tx.journal.read_bytes(),old)
        prior.symlink_to(self.old)
        self.tx.recover()
        self.assertTrue(self.tx.reboot_info()['rebootNeeded'])

    def test_gc_roots_hold_until_explicit_success_confirmation(self):
        self.assertEqual(self.receive(),'prepared-for-boot')
        self.assertTrue(self.tx.hold.exists())
        self.assertEqual(self.tx.root_pair[0].resolve(),self.old)
        self.assertEqual(self.tx.root_pair[1].resolve(),self.new)
        with self.assertRaises(ValueError): self.tx.confirm_booted(self.key,F.b(self.cfg))
        self.reboot(self.old)
        self.select(1)
        with self.assertRaises(ValueError): self.tx.confirm_booted(self.key,F.b(self.cfg))
        self.assertTrue(self.tx.hold.exists())
        self.select(2)
        self.reboot(self.new)
        self.tx.confirm_booted(self.key,F.b(self.cfg))
        self.assertFalse(self.tx.hold.exists())
        self.assertTrue(all(not p.is_symlink() for p in self.tx.root_pair))
        self.assertTrue((self.root/'system-1-link').is_symlink())

    def test_gc_marker_and_root_manipulation_fail_closed(self):
        self.assertEqual(self.receive(),'prepared-for-boot')
        self.reboot(self.new)
        old=self.tx.root_pair[0]; old.unlink(); old.symlink_to(self.new)
        with self.assertRaises(ValueError): self.tx.confirm_booted(self.key,F.b(self.cfg))
        self.assertTrue(self.tx.hold.exists())
        self.assertEqual(old.resolve(),self.new)
        old.unlink(); old.symlink_to(self.old)
        self.tx.confirm_booted(self.key,F.b(self.cfg))

    def test_native_stable_notice_no_automatic_reboot(self):
        self.assertEqual(self.receive(),'prepared-for-boot')
        self.tx.publish_result('prepared-for-boot')
        notice=N.parse_notice(self.tx.notice.read_bytes(),stable=True)
        self.assertTrue(notice.reboot_needed)
        event,_=N.next_event(notice,N.Seen(),stable=True)
        self.assertIsNotNone(event.reboot_sequence)
        calls=[]
        result=N.reboot_request(notice.reboot_sequence,notice.reboot_target,
            read=lambda:notice,session=lambda:N.Session(True,True),
            prepared=lambda _:True,current_boot=lambda _:True,
            confirm=lambda:False,call=lambda *a,**kw:calls.append(a))
        self.assertFalse(result); self.assertEqual(calls,[])
        self.tx.publish_result('major-review-required')
        major=N.parse_notice(self.tx.notice.read_bytes(),stable=True)
        self.assertFalse(major.reboot_needed)
        event,_=N.next_event(major,N.Seen(),stable=True)
        self.assertIn('revisión',event.title)
        self.assertIsNone(event.reboot_sequence)
        with self.assertRaises(ValueError): N.parse_notice(self.tx.notice.read_bytes())
        self.reboot(self.old); self.select(1)
        self.tx.refresh_notice()
        fallback=N.parse_notice(self.tx.notice.read_bytes(),stable=True)
        self.assertEqual(fallback.status,'rollback-held')
        self.assertFalse(fallback.reboot_needed)

    def test_commit_journal_rejects_tampered_phase_and_pin(self):
        atomic=U.atomic
        def fail_prepared(path,data,*args,**kw):
            if path==self.tx.prepared: raise RuntimeError('cut')
            return atomic(path,data,*args,**kw)
        with patch.object(U,'atomic',side_effect=fail_prepared),self.assertRaises(RuntimeError):
            self.receive()
        prior=self.tx.journal.read_bytes(); data=json.loads(prior)
        for change in (dict(phase='prepared'),dict(before=data['after']),dict(generation='99'),dict(sequence=3)):
            bad=dict(data,**change)
            if 'before' in change:
                # Alter a non-Nixpkgs node explicitly.
                lock=json.loads(bad['before']); lock['root']='wrong'; bad['before']=json.dumps(lock)
            self.tx.journal.write_bytes(F.b(bad))
            with self.assertRaises(ValueError): self.tx.recover()
            self.assertEqual(json.loads(self.tx.journal.read_bytes()),bad)
        self.tx.journal.write_bytes(prior)
        self.tx.recover()
        self.assertTrue(self.tx.reboot_info()['rebootNeeded'])

    def test_confirm_revalidates_all_applied_evidence_before_unlink(self):
        self.assertEqual(self.receive(),'prepared-for-boot')
        self.reboot(self.new)
        roots=self.tx.root_pair
        prior=self.root/'system-1-link'
        prior.unlink()
        with self.assertRaises(ValueError): self.tx.confirm_booted(self.key,F.b(self.cfg))
        prior.symlink_to(self.new)
        with self.assertRaises(ValueError): self.tx.confirm_booted(self.key,F.b(self.cfg))
        prior.unlink(); prior.symlink_to(self.old)
        for closure in (self.old,self.new):
            path=closure/'etc/os-release'; original=path.read_bytes()
            path.write_text('VERSION_ID=27.05\nAYUSOS_RELEASE=1.0-STABLE\n')
            with self.assertRaises(ValueError): self.tx.confirm_booted(self.key,F.b(self.cfg))
            self.assertTrue(all(root.is_symlink() for root in roots))
            path.write_bytes(original)
        for path,modify in (
            (self.tx.sequence,lambda _: b'1'),
            (self.tx.cache,lambda raw: F.b(dict(json.loads(raw),sequence=1))),
            (self.tx.cache,lambda raw: F.b(dict(json.loads(raw),sha256='0'*64))),
            (self.tx.cache,lambda raw: F.b(dict(json.loads(raw),observedAt=0))),
            (self.tx.prepared,lambda raw: F.b(dict(json.loads(raw),target=str(self.old)))),
            (self.tx.lock,lambda raw: raw+b' '),
            (self.tx.managed,lambda _: b'["tree"]\n'),
            (self.tx.hold,lambda raw: F.b(dict(json.loads(raw),manifest='corrupted'))),
            (self.tx.hold,lambda raw: F.b(dict(json.loads(raw),signature='AAAA'))),
            (self.tx.hold,lambda raw: F.b(dict(json.loads(raw),observedAt=0))),
        ):
            original=path.read_bytes(); path.write_bytes(modify(original))
            with self.subTest(path=path.name),self.assertRaises((ValueError,subprocess.CalledProcessError)):
                self.tx.confirm_booted(self.key,F.b(self.cfg))
            self.assertTrue(self.tx.hold.exists())
            self.assertTrue(all(root.is_symlink() for root in roots))
            path.write_bytes(original)
        self.tx.confirm_booted(self.key,F.b(self.cfg))
        self.assertFalse(self.tx.hold.exists())

    def test_confirm_rejects_noncanonical_closures_and_unsafe_private_paths(self):
        self.assertEqual(self.receive(),'prepared-for-boot')
        self.reboot(self.new)
        saved=self.tx.hold.read_bytes()
        new_alias=self.root/'alias'; new_alias.symlink_to(self.new)
        data=dict(json.loads(saved),new=str(new_alias))
        self.tx.hold.write_bytes(F.b(data))
        with self.assertRaises(ValueError): self.tx.confirm_booted(self.key,F.b(self.cfg))
        self.tx.hold.write_bytes(saved)
        for path in (self.tx.hold,self.tx.cache,self.tx.sequence,self.tx.prepared,self.tx.state,self.tx.gcroots,self.new):
            mode=path.stat().st_mode & 0o777
            path.chmod(mode|0o022)
            with self.subTest(path=path),self.assertRaises(ValueError): self.tx.confirm_booted(self.key,F.b(self.cfg))
            path.chmod(mode)
        self.assertTrue(all(root.is_symlink() for root in self.tx.root_pair))
        self.assertTrue(self.tx.hold.exists())
        self.tx.confirm_booted(self.key,F.b(self.cfg))

    def test_confirm_interruption_revalidates_before_resuming_root_removal(self):
        self.assertEqual(self.receive(),'prepared-for-boot')
        self.reboot(self.new)
        original=U.sync_dir
        def fail_gc(path):
            if path==self.tx.gcroots: raise RuntimeError('cut after first unlink')
            return original(path)
        with patch.object(U,'sync_dir',side_effect=fail_gc),self.assertRaises(RuntimeError):
            self.tx.confirm_booted(self.key,F.b(self.cfg))
        self.assertTrue(json.loads(self.tx.hold.read_bytes())['releaseAuthorized'])
        self.assertFalse(self.tx.root_pair[0].is_symlink())
        self.assertTrue(self.tx.root_pair[1].is_symlink())
        prior=self.root/'system-1-link'; prior.unlink()
        with self.assertRaises(ValueError): self.tx.confirm_booted(self.key,F.b(self.cfg))
        self.assertTrue(self.tx.root_pair[1].is_symlink())
        prior.symlink_to(self.old)
        self.tx.confirm_booted(self.key,F.b(self.cfg))
        self.assertFalse(self.tx.hold.exists())

    def _test_orphan_cut(self,stage):
        for stage in (stage,):
            # Both cases use independent state/VM paths by clearing only
            # synthetic state before next case; never production cleanup.
            original=self.tx.protect
            def interrupted(old,new,generation):
                if stage=='marker':
                    atomic=U.atomic
                    def cut(path,data,*args,**kw):
                        result=atomic(path,data,*args,**kw)
                        if path==self.tx.hold: raise RuntimeError('cut marker')
                        return result
                    with patch.object(U,'atomic',side_effect=cut): original(old,new,generation)
                else:
                    original(old,new,generation)
                    raise RuntimeError('cut before journal')
            with patch.object(self.tx,'protect',side_effect=interrupted),self.assertRaises(RuntimeError):
                self.receive()
            self.assertTrue(self.tx.hold.exists()); self.assertFalse(self.tx.journal.exists())
            with self.assertRaises(ValueError): self.tx.confirm_booted(self.key,F.b(self.cfg))
            self.assertTrue(self.tx.hold.exists())
            # Recovery retries identical signed transaction in same boot; it
            # fills missing roots and requires exact binding to existing marker.
            self.assertEqual(self.receive(),'prepared-for-boot')

    def test_cut_after_marker(self): self._test_orphan_cut('marker')
    def test_cut_after_roots_before_journal(self): self._test_orphan_cut('roots')

    def test_explicit_orphan_recovery_after_reboot_preserves_old_generation(self):
        original=self.tx.protect
        def interrupted(*args):
            original(*args)
            raise RuntimeError('cut before journal')
        with patch.object(self.tx,'protect',side_effect=interrupted),self.assertRaises(RuntimeError):
            self.receive()
        self.reboot(self.old)
        self.assertTrue(self.tx.hold.exists())
        self.assertFalse(self.tx.journal.exists())
        saved=self.tx.managed.read_bytes(); self.tx.managed.write_text('["tree"]\n')
        with self.assertRaises(ValueError): self.tx.recover_orphan(self.key,F.b(self.cfg))
        self.tx.managed.write_bytes(saved)
        self.assertTrue(all(root.is_symlink() for root in self.tx.root_pair))
        self.tx.recover_orphan(self.key,F.b(self.cfg))
        self.assertFalse(self.tx.hold.exists())
        self.assertTrue((self.root/'system-1-link').is_symlink())
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertEqual(self.tx.lock.read_bytes(),self.base_lock)
        self.assertEqual(self.tx.sequence.read_text(),'1')
        self.assertEqual(self.receive(),'prepared-for-boot')

    def test_recovery_refuses_tampered_signature_and_redirected_rollback(self):
        self.failure='during-boot'
        original=self.tx.recover
        def cut():
            if self.tx.journal.exists(): raise RuntimeError('cut')
            return original()
        with patch.object(self.tx,'recover',side_effect=cut),self.assertRaises(RuntimeError):
            self.receive()
        self.assertEqual(json.loads(self.tx.journal.read_bytes())['phase'],'activating')
        self.assertEqual(self.profile.resolve(),self.new)
        hold=self.tx.hold.read_bytes()
        self.tx.hold.write_bytes(F.b(dict(json.loads(hold),signature='AAAA')))
        with self.assertRaises(subprocess.CalledProcessError): self.tx.recover()
        self.assertEqual(self.profile.resolve(),self.new)
        self.tx.hold.write_bytes(hold)
        rollback=self.old/'bin/switch-to-configuration'
        outside=Path(sys.executable).resolve(strict=True)
        self.assertNotIn(self.root,outside.parents)
        rollback.unlink(); rollback.symlink_to(outside)
        with self.assertRaises(ValueError): self.tx.recover()
        self.assertEqual(self.profile.resolve(),self.new)
        self.assertTrue(self.tx.journal.exists())
        rollback.unlink(); rollback.write_text('#!/bin/sh\nexit 0\n'); rollback.chmod(0o755)
        self.tx.recover()
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertFalse(self.tx.journal.exists())

    def _orphan_and_later_notice(self):
        protect=self.tx.protect
        def interrupted(*args):
            protect(*args)
            raise RuntimeError('cut before journal')
        with patch.object(self.tx,'protect',side_effect=interrupted),self.assertRaises(RuntimeError):
            self.receive()
        self.reboot(self.old)
        pending={k:v for k,v in self.obj.items() if k in P.BASE_FIELDS}
        pending.update(approved=False,sequence=3)
        self.assertEqual(self.receive(pending),'pending')
        self.assertEqual(json.loads(self.tx.cache.read_bytes())['sequence'],3)
        self.assertTrue(self.tx.hold.exists())
        self.assertFalse(self.tx.journal.exists())

    def test_orphan_after_newer_authenticated_notice_preserves_watermark(self):
        self._orphan_and_later_notice()
        watermark=self.tx.cache.read_bytes()
        self.tx.recover_orphan(self.key,F.b(self.cfg))
        self.assertEqual(self.tx.cache.read_bytes(),watermark)
        self.assertEqual(self.tx.sequence.read_text(),'1')
        self.assertFalse(self.tx.hold.exists())
        self.assertTrue((self.root/'system-1-link').is_symlink())
        with self.assertRaises(ValueError): self.receive()
        self.obj['sequence']=4
        self.assertEqual(self.receive(),'prepared-for-boot')

    def test_orphan_rejects_later_watermark_corruption_or_applied_prepared_conflict(self):
        self._orphan_and_later_notice()
        original=self.tx.cache.read_bytes()
        good=json.loads(original)
        for change in (dict(sequence=1),dict(sequence=True),dict(sequence=2,sha256='0'*64),
                       dict(sha256='bad'),dict(observedAt=0),dict(observedAt=10**15),
                       dict(productRelease='9.0-STABLE'),dict(channel=U.CURRENT_CHANNEL),
                       dict(extra='unexpected')):
            self.tx.cache.write_bytes(F.b(dict(good,**change)))
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.tx.recover_orphan(self.key,F.b(self.cfg))
            self.assertTrue(self.tx.hold.exists())
            self.assertTrue(all(root.is_symlink() for root in self.tx.root_pair))
        self.tx.cache.write_bytes(original)
        self.tx.sequence.write_text('2')
        with self.assertRaises(ValueError): self.tx.recover_orphan(self.key,F.b(self.cfg))
        self.tx.sequence.write_text('1')
        U.atomic(self.tx.prepared,F.b(dict(channel=P.CHANNEL,sequence=3,target=str(self.new),
                                preparedAt=good['observedAt'],preparedBootId=self.tx.boot_identity())))
        with self.assertRaises(ValueError): self.tx.recover_orphan(self.key,F.b(self.cfg))
        self.assertTrue(self.tx.hold.exists())
        self.assertTrue(all(root.is_symlink() for root in self.tx.root_pair))
        self.tx.prepared.unlink()
        self.tx.recover_orphan(self.key,F.b(self.cfg))
        self.assertEqual(self.tx.cache.read_bytes(),original)

    def test_committed_recovery_rejects_corrupted_watermark_before_any_mutation(self):
        atomic=U.atomic
        def fail_prepared(path,data,*args,**kw):
            if path==self.tx.prepared: raise RuntimeError('cut before prepared marker')
            return atomic(path,data,*args,**kw)
        with patch.object(U,'atomic',side_effect=fail_prepared),self.assertRaises(RuntimeError):
            self.receive()
        self.assertEqual(json.loads(self.tx.journal.read_bytes())['phase'],'committed')
        watermark=self.tx.cache.read_bytes()
        good=json.loads(watermark)
        journal=self.tx.journal.read_bytes(); hold=self.tx.hold.read_bytes()
        lock=self.tx.lock.read_bytes(); catalog=self.tx.managed.read_bytes()
        seq=self.tx.sequence.read_bytes()
        for change in (dict(sha256='0'*64,observedAt=0),dict(sequence=3),dict(sequence=True),
                       dict(observedAt=10**15),dict(productRelease='9.0-STABLE'),
                       dict(extra='unexpected')):
            self.tx.cache.write_bytes(F.b(dict(good,**change)))
            command_count=len(self.commands)
            with self.subTest(change=change),self.assertRaises(ValueError): self.tx.recover()
            self.assertEqual(len(self.commands),command_count)
            self.assertEqual(self.tx.journal.read_bytes(),journal)
            self.assertEqual(self.tx.hold.read_bytes(),hold)
            self.assertEqual(self.tx.lock.read_bytes(),lock)
            self.assertEqual(self.tx.managed.read_bytes(),catalog)
            self.assertEqual(self.tx.sequence.read_bytes(),seq)
            self.assertFalse(self.tx.prepared.exists())
            self.assertTrue(all(root.is_symlink() for root in self.tx.root_pair))
        self.tx.cache.write_bytes(watermark)
        self.tx.recover()
        self.assertTrue(self.tx.reboot_info()['rebootNeeded'])
        self.assertFalse(self.tx.journal.exists())

    # Base fixture checks command array strictly. AC detection is an expected
    # read-only system call in the real coordinator, so ignore only this call
    # in the command accounting while preserving its result.
    def run_cmd(self,args,**kwargs):
        if args == ['systemd-ac-power']:
            return subprocess.CompletedProcess(args,0 if self.power else 1)
        return super().run_cmd(args,**kwargs)

if __name__=='__main__': unittest.main()
