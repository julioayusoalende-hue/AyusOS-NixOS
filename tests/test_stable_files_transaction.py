"""Private stable schema3 coordinator; synthetic signatures, closures and commands only."""
import base64
import copy
import json
from pathlib import Path
import subprocess
import unittest
import sys
import stat
from unittest.mock import patch
import test_stable_transaction_fixture as T
import stable_policy as P
import stable_files as F
import stable_update as S
import update_system as U

REPO=Path(__file__).resolve().parents[1]

def sign_evidence(obj):
    digest=F.sha(F.canonical({k:obj[k] for k in ('productRelease','commit','previous','nixpkgs','managed','source')}))
    obj['validation']={d:dict(candidateSha256=digest,tests={name:dict(candidateSha256=digest,pass_=True,evidence='e'*64) for name in P.ROUTINE_TESTS}) for d in ('kde','xfce')}
    for d in obj['validation'].values():
        for gate in d['tests'].values():gate['pass']=gate.pop('pass_')

class StableFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):T.StableTransactionFixture.setUpClass.__func__(cls)
    @classmethod
    def tearDownClass(cls):T.StableTransactionFixture.tearDownClass.__func__(cls)
    select=T.StableTransactionFixture.select
    reboot=T.StableTransactionFixture.reboot
    run_cmd=T.StableTransactionFixture.run_cmd
    def setUp(self):
        T.StableTransactionFixture.setUp(self)
        gc=self.root/'gcroots';gc.mkdir()
        original_lock=self.tx.lock.read_bytes()
        self.cfg['schemaVersion']=P.SCHEMA
        T.install_channel(self)
        self.obj['schemaVersion']=P.SCHEMA;self.obj.pop('images')
        self.obj['nixpkgs']=copy.deepcopy(self.obj['previous']) # own declarative update, no upstream change
        self.obj['managed']=dict(packages=[],previousSha256=F.sha(b'[]\n'),sha256=F.sha(b'[]\n'))
        self.names=['config/dolphinrc','config/kwinrc',F.PATHS_FILE]
        self.names.sort()
        # Real installer target preparation using readonly Nix-store-like
        # source, rather than a synthetic 0644 destination.
        sys.path.insert(0,str(REPO/'installer'))
        import target as installer
        payload=self.root/'readonly-payload';payload.mkdir()
        (payload/'config').mkdir()
        for name in F.ALLOWED_FILES:
            (payload/name).write_bytes((REPO/name).read_bytes())
        (payload/F.PATHS_FILE).write_bytes(F.canonical(self.names))
        (payload/'config/managed-packages.json').write_bytes(b'[]\n')
        (payload/'flake.lock').write_bytes(original_lock)
        for file in payload.rglob('*'):file.chmod(0o555 if file.is_dir() else 0o444)
        payload.chmod(0o555)
        target=self.root/'target';target.mkdir()
        try:
            with patch.object(installer,'graphics_config',return_value=''):
                installer.prepare_target(target,'xfce',payload)
        finally:
            payload.chmod(0o755)
            for path in payload.rglob('*'):path.chmod(0o755 if path.is_dir() else 0o644)
        self.source=target/'etc/nixos'
        self.tx=S.StableTransaction(self.source,self.state,self.profile,self.booted,self.bootid,self.local,gcroots=gc,fixture_root=self.root)
        (self.old/'bin').mkdir();p=self.old/'bin/switch-to-configuration';p.write_text('#!/bin/sh\nexit 0\n');p.chmod(0o755)
        self.tx.sequence.write_text('1');self.tx.sequence.chmod(0o600)
        self.assertEqual(stat.S_IMODE(self.tx.managed.stat().st_mode),0o644)
        self.hardware=self.source/'hardware-configuration.nix';self.hardware.write_text('# local hardware unchanged\n')
        self.profile_file=self.source/'ayusos-profile.nix';self.profile_file.write_text('# local user overrides\n')
        self.old_raw=(self.source/'ayusos/config/kwinrc').read_bytes()
        self.new_raw=self.old_raw.replace(b'AnimationDuration=100',b'AnimationDuration=120')
        self.assertNotEqual(self.old_raw,self.new_raw)
        current={name:F.sha((self.source/F.PREFIX/name).read_bytes()) for name in self.names}
        target=dict(current);target['config/kwinrc']=F.sha(self.new_raw)
        (self.old/'etc'/F.CATALOG).write_bytes(F.canonical(current))
        (self.new/'etc'/F.CATALOG).write_bytes(F.canonical(target))
        self.obj['source']=dict(previousSha256=F.sha(F.canonical(current)),sha256=F.sha(F.canonical(target)),files=[dict(path='config/kwinrc',beforeSha256=F.sha(self.old_raw),afterSha256=F.sha(self.new_raw),data=base64.b64encode(self.new_raw).decode())])
        sign_evidence(self.obj)
        self.original=F.snapshot(self.source,self.tx.owner)

    def receive3(self,obj=None,**kwargs):
        sy=self.signed(obj or self.obj);sig=self.sig.read_bytes()
        return S.check_once(self.tx,self.key,T.b(self.cfg),download=lambda _: (sy,sig),prefetch=lambda *args:None,**kwargs)

    def test_own_declared_file_update_no_iso_and_restore_old_source(self):
        self.assertEqual(self.receive3(),'prepared-for-boot')
        self.assertEqual((self.source/'ayusos/config/kwinrc').read_bytes(),self.new_raw)
        self.assertEqual(self.booted.resolve(),self.old);self.assertEqual(self.profile.resolve(),self.new)
        self.assertEqual(self.hardware.read_text(),'# local hardware unchanged\n')
        self.assertEqual(self.profile_file.read_text(),'# local user overrides\n')
        self.assertTrue(all(p.is_symlink() for p in self.tx.root_pair))
        self.reboot(self.old);self.select(1)
        self.assertEqual(self.receive3(),'rollback-held')
        self.tx.restore_rollback(self.key,T.b(self.cfg))
        self.assertEqual(F.snapshot(self.source,self.tx.owner),self.original)
        self.assertTrue(all(p.is_symlink() for p in self.tx.root_pair))
        self.assertEqual(self.tx.sequence.read_text(),'2')
        self.assertEqual(self.receive3(),'rollback-held')

    def test_confirm_new_boot_immutable_catalog_and_no_replay(self):
        self.assertEqual(self.receive3(),'prepared-for-boot')
        self.reboot(self.new)
        self.assertEqual(self.receive3(),'confirm-needed')
        self.tx.confirm_booted(self.key,T.b(self.cfg))
        self.assertFalse(self.tx.hold.exists())
        self.assertFalse(any(p.is_symlink() for p in self.tx.root_pair))
        self.assertEqual(self.receive3(),'current')

    def test_check_only_manual_exact_digest_and_no_apply_if_wrong_digest(self):
        self.assertEqual(self.receive3(check_only=True),'available')
        self.assertTrue(self.tx.manual_allowed)
        self.assertFalse(self.tx.hold.exists());self.assertEqual(F.snapshot(self.source,self.tx.owner),self.original)
        before=self.tx.cache.read_bytes()
        with self.assertRaises(ValueError):self.receive3(explicit_digest='0'*64)
        self.assertEqual(self.tx.cache.read_bytes(),before)
        digest=F.sha(self.signed(self.obj))
        self.assertEqual(self.receive3(explicit_digest=digest),'prepared-for-boot')

    def test_unsafe_local_managed_source_fails_before_build(self):
        p=self.source/'ayusos/config/dolphinrc';p.write_bytes(p.read_bytes()+b'# local edit\n')
        before=F.snapshot(self.source,self.tx.owner)
        with self.assertRaises(ValueError):self.receive3()
        self.assertEqual(F.snapshot(self.source,self.tx.owner),before)
        self.assertFalse(self.tx.hold.exists())
        self.assertFalse(any(a[:2]==['nixos-rebuild','build'] for a in self.commands))

    def test_stage_file_or_hardware_edit_rejected_before_profile_activation(self):
        cmd=self.run_cmd
        def tamper(args,**kw):
            result=cmd(args,**kw)
            if args[:2]==['nixos-rebuild','build']:
                (Path(kw['cwd'])/'config/hardware-configuration.nix').write_text('# external stage edit\n')
            return result
        with patch.object(U.subprocess,'run',side_effect=tamper),self.assertRaises(ValueError):
            self.receive3()
        self.assertEqual(F.snapshot(self.source,self.tx.owner),self.original)
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertFalse(any(a[:2]==['nixos-rebuild','boot'] for a in self.commands))

    def test_after_first_file_write_failure_reconciles_source_and_profile(self):
        atomic=U.atomic
        def interrupted(path,data,*a,**kw):
            result=atomic(path,data,*a,**kw)
            if path==self.source/'ayusos/config/kwinrc' and data==self.new_raw:
                raise RuntimeError('interrupted after own file write')
            return result
        with patch.object(U,'atomic',side_effect=interrupted),self.assertRaises(RuntimeError):
            self.receive3()
        self.assertEqual(F.snapshot(self.source,self.tx.owner),self.original)
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertTrue(self.tx.hold.exists())

    def test_schema_rejects_traversal_commands_duplicates_unknown_values(self):
        for name,raw in (
            ('../hardware-configuration.nix',self.new_raw),
            ('modules/maintenance.nix',b'{}'),
            ('config/kwinrc',self.new_raw+b'Command=sh\n'),
            ('config/kwinrc',self.new_raw.replace(b'glideEnabled=false',b'glideEnabled=true')),
            ('config/kwinrc',self.new_raw.replace(b'AnimationDuration=120',b'AnimationDuration=5000')),
            ('config/kwinrc',self.new_raw.replace(b'[Plugins]',b'[Plugins][$i]')),
            ('config/kwinrc',self.new_raw+b'[Plugins]\nscaleEnabled=true\n')):
            obj=copy.deepcopy(self.obj)
            row=obj['source']['files'][0];row.update(path=name,data=base64.b64encode(raw).decode(),afterSha256=F.sha(raw))
            sign_evidence(obj)
            with self.subTest(name=name,raw=raw[-32:]),self.assertRaises(ValueError):self.receive3(obj)
        obj=copy.deepcopy(self.obj);obj['source']['files'].append(obj['source']['files'][0]);sign_evidence(obj)
        with self.assertRaises(ValueError):self.receive3(obj)
        self.assertEqual(F.snapshot(self.source,self.tx.owner),self.original)

    def test_check_only_cannot_reconcile_interrupted_journal(self):
        atomic=U.atomic
        def fail_prepared(path,data,*a,**kw):
            if path==self.tx.prepared:raise RuntimeError('cut before prepared marker')
            return atomic(path,data,*a,**kw)
        with patch.object(U,'atomic',side_effect=fail_prepared),self.assertRaises(RuntimeError):self.receive3()
        before=self.tx.journal.read_bytes();snap=F.snapshot(self.source,self.tx.owner);commands=list(self.commands)
        self.assertEqual(self.receive3(check_only=True),'rollback-held')
        self.assertEqual(self.tx.journal.read_bytes(),before)
        self.assertEqual(F.snapshot(self.source,self.tx.owner),snap)
        # Signing fixture adds actual OpenSSL call but no recorded privileged command.
        self.assertEqual(self.commands,commands)
        self.tx.recover()
        self.assertFalse(self.tx.journal.exists())

    def test_bad_evidence_and_unapproved_major_never_build(self):
        obj=copy.deepcopy(self.obj);obj['validation']['kde']['tests']['branding-defaults']['candidateSha256']='f'*64
        with self.assertRaises(ValueError):self.receive3(obj)
        obj={k:v for k,v in self.obj.items() if k in P.BASE_FIELDS}
        obj.update(approved=False,transition=dict(kind='major',fromNixos='26.11',toNixos='27.05'))
        self.assertEqual(self.receive3(obj),'major-review-required')
        self.assertFalse(self.tx.hold.exists())
        self.assertEqual(F.snapshot(self.source,self.tx.owner),self.original)

    def test_unsigned_and_target_catalog_mismatch_fail(self):
        raw=self.signed(self.obj);sig=self.sig.read_bytes()
        with self.assertRaises(subprocess.CalledProcessError):
            S.check_once(self.tx,self.key,T.b(self.cfg),download=lambda _: (raw+b' ',sig),prefetch=lambda *args:None)
        (self.new/'etc'/F.CATALOG).write_text('{}')
        with self.assertRaises(ValueError):self.receive3()
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertEqual(F.snapshot(self.source,self.tx.owner),self.original)

if __name__=='__main__':unittest.main()
