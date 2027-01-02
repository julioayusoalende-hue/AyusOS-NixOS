"""Integration laboratory only: entirely disposable profiles and fake OS commands.

Combines exact stable policy with actual RC transaction journal code, without
making stable an accepted production channel. No CLI, feed, or host activation.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import test_stable_policy as F
b = F.b
import stable_policy as P
import update_system as U

def install_channel(fixture):
    """Mirror the current synthetic channel in both Nix closure fixtures."""
    for closure in (fixture.old,fixture.new):
        etc=closure/'etc/ayusos'
        (etc/'stable-update-public.pem').write_bytes(fixture.key.read_bytes())
        (etc/'stable-channel.json').write_bytes(b(fixture.cfg))

# Reuse only synthetic signature/manifest setup; don't inherit duplicate tests.
class StableTransactionFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        F.StablePolicy.setUpClass.__func__(cls)
    @classmethod
    def tearDownClass(cls):
        F.StablePolicy.tearDownClass.__func__(cls)
    def setUp(self):
        F.StablePolicy.setUp(self)
        self.signed = F.StablePolicy.signed.__get__(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.old=self.root/'old'
        self.new=self.root/'new'
        self.state=self.root/'state'; self.state.mkdir()
        self.source=self.root/'config'
        self.bootid=self.root/'boot-id'; self.bootid.write_text('10000000-1111-2222-3333-444444444444')
        self.profile=self.root/'system'
        self.booted=self.root/'booted-system'
        self.tx=U.Update(self.source,self.state,self.profile,self.booted,boot_id=self.bootid,
                         channel=U.CURRENT_CHANNEL)
        # Production Update() rejects STABLE. Explicitly adapt only the test
        # fixture after construction, never globally mutate accepted channels.
        self.tx.channel=P.CHANNEL
        self.tx.sequence=self.state/'update-sequence-stable'
        self.tx.cache=self.state/'stable-watermark.json'
        self.tx.check=self.state/'check-stable.json'
        self.tx.prepared=self.state/'prepared-system-stable.json'
        self.tx.notice=self.state/'notice-stable.json'
        for i,path in enumerate((self.old,self.new),1):
            (path/'etc/ayusos').mkdir(parents=True)
            (path/'etc/ayusos/release-identity.json').write_bytes(b(self.local))
            (path/'etc/os-release').write_text('VERSION_ID=26.11\nAYUSOS_RELEASE=1.0-STABLE\n')
            (self.root/f'system-{i}-link').symlink_to(path)
        self.select(1)
        self.booted.symlink_to(self.old)
        self.tx.managed.parent.mkdir(parents=True)
        self.tx.managed.write_text('[]\n')
        lock=json.loads((Path(__file__).resolve().parents[1]/'flake.lock').read_bytes())
        lock['nodes']['nixpkgs']['locked']=self.obj['previous']
        self.tx.lock.write_bytes(b(lock))
        self.base_lock=self.tx.lock.read_bytes()
        self.state.joinpath('verified-rc3.json').write_bytes(b'old RC cache')
        self.tx.sequence.write_text('1')
        self.commands=[]
        self.power=True
        self.failure=None
        self.real_run=subprocess.run
        self.enterContext(patch.object(U.subprocess,'run',side_effect=self.run_cmd))
        self.enterContext(patch.object(U.os,'sync'))

    def select(self,generation):
        self.profile.unlink(missing_ok=True)
        self.profile.symlink_to(f'system-{generation}-link')
    def reboot(self,path):
        self.booted.unlink()
        self.booted.symlink_to(path)
        self.bootid.write_text('20000000-1111-2222-3333-444444444444')
    def run_cmd(self,args,**kwargs):
        if args[0]=='openssl':
            return self.real_run(args,**kwargs)
        self.commands.append(args)
        if args==['systemd-ac-power']:
            return subprocess.CompletedProcess(args,0 if self.power else 1)
        if args[:2]==['nixos-rebuild','build']:
            (Path(kwargs['cwd'])/'result').symlink_to(self.new)
        elif args[:2]==['nixos-rebuild','boot']:
            self.select(2)
            if self.failure=='during-boot':
                raise subprocess.CalledProcessError(1,args)
        elif args[0]=='nix-env':
            self.assertEqual(args[-1],'1')
            self.select(1)
        elif args==[str(self.old)+'/bin/switch-to-configuration','boot']:
            self.select(1)
        else:
            raise AssertionError(f'Unexpected command {args!r}')

    def receive(self,obj=None, *, reject_target=False):
        # The real transaction helper is tested, but the coordinator remains a
        # lab. Production still requires root-owned config and input isolation.
        self.tx.recover()
        obj=self.obj if obj is None else obj
        raw=self.signed(obj)
        release=P.verify(raw,self.sig,self.key,self.local)
        seen=json.loads(self.tx.cache.read_bytes()) if self.tx.cache.exists() else None
        before=self.tx.lock.read_text()
        lock=json.loads(before)
        old=Path(self.tx.resolved(self.profile))
        booted=self.tx.resolved(self.booted)
        generation=Path(os.readlink(self.profile)).name.split('-')[1]
        prior=self.profile.parent/f'system-{generation}-link'
        action,watermark=P.decision(release,local=self.local,config=self.cfg,raw=raw,
                             seen=seen,applied=int(self.tx.sequence.read_text()),
                             now=int(time.time()),old_lock=lock['nodes']['nixpkgs']['locked'],
                             old_catalog=self.tx.managed.read_text(),booted=booted,
                             selected=str(old),previous_generation=U.Update.resolved(prior),
                             on_ac=self.power,fallback=self.tx.boot_fallback())
        U.atomic(self.tx.cache,b(watermark))
        if action!='prepare': return action
        P.verify_prior_generation(self.profile,generation,old,self.local)
        # In the lab, the real source .version validator runs against a tiny
        # synthetic fixture, not a nix-prefetch network request.
        src=self.root/'source-proof'; src.mkdir(exist_ok=True)
        (src/'.version').write_text('27.05' if reject_target else '26.11')
        P.verify_prefetched_release(dict(hash=release['nixpkgs']['narHash'],storePath=str(src)),
                                    src,'26.11',release['nixpkgs'])
        # Inject closure validation at the real build result boundary, before
        # any boot activation call, using test-local run wrapper.
        delegate=self.run_cmd
        def validated_run(args,**kwargs):
            result=delegate(args,**kwargs)
            if args[:2]==['nixos-rebuild','build']:
                closure=(Path(kwargs['cwd'])/'result').resolve(strict=True)
                P.verify_generation(closure,self.local)
                P.verify_prior_generation(self.profile,generation,old,self.local)
            return result
        lock['nodes']['nixpkgs']['locked']=release['nixpkgs']
        with patch.object(U.subprocess,'run',side_effect=validated_run):
            self.tx.apply(json.dumps(lock),release['sequence'],
                           managed=(self.tx.managed.read_text(),P.package_data(release)),
                           expected=before,release=release,require_ac=True)
        return 'prepared-for-boot'

    def test_authenticated_staged_reboot_and_manual_rollback(self):
        self.assertEqual(self.receive(),'prepared-for-boot')
        self.assertEqual(self.profile.resolve(),self.new)
        self.assertEqual(self.booted.resolve(),self.old)
        self.assertTrue(self.tx.reboot_info()['rebootNeeded'])
        self.assertEqual(self.tx.sequence.read_text(),'2')
        self.assertFalse(self.tx.journal.exists())
        self.assertTrue((self.root/'system-1-link').is_symlink())
        before=len(self.commands)
        self.assertEqual(self.receive(),'current')
        self.assertEqual(len(self.commands),before)
        self.reboot(self.old)
        self.select(1)
        self.assertTrue(self.tx.boot_fallback())
        self.assertFalse(self.tx.reboot_info()['rebootNeeded'])
        self.assertEqual(self.receive(),'rollback-held')
        self.assertEqual(len(self.commands),before)
        self.assertEqual(self.state.joinpath('verified-rc3.json').read_bytes(),b'old RC cache')
        self.assertFalse(any(c[:2]==['nixos-rebuild','switch'] or c[0] in ('reboot','systemctl') for c in self.commands))

    def test_authenticated_wrong_source_and_wrong_built_closure(self):
        with self.assertRaises(ValueError): self.receive(reject_target=True)
        self.assertEqual(self.commands,[])
        (self.new/'etc/os-release').write_text('VERSION_ID=27.05\nAYUSOS_RELEASE=1.0-STABLE\n')
        with self.assertRaises(ValueError): self.receive()
        self.assertFalse(any(c[:2]==['nixos-rebuild','boot'] for c in self.commands))
        self.assertEqual(self.tx.lock.read_bytes(),self.base_lock)
        self.assertEqual(self.profile.resolve(),self.old)

    def test_interrupted_activation_rolls_back(self):
        self.failure='during-boot'
        with self.assertRaises(subprocess.CalledProcessError): self.receive()
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertEqual(self.tx.lock.read_bytes(),self.base_lock)
        self.assertEqual(self.tx.managed.read_text(),'[]\n')
        self.assertEqual(self.tx.sequence.read_text(),'1')
        self.assertFalse(self.tx.journal.exists())
        self.assertFalse(self.tx.reboot_info()['rebootNeeded'])
        self.assertTrue(any(c[0]=='nix-env' for c in self.commands))

    def test_review_only_and_power_no_build(self):
        obj={k:v for k,v in self.obj.items() if k in P.BASE_FIELDS}
        obj.update(approved=False,sequence=3,transition=dict(kind='major',fromNixos='26.11',toNixos='27.05'))
        self.assertEqual(self.receive(obj),'major-review-required')
        self.assertEqual(self.commands,[])
        with self.assertRaises(ValueError): self.receive()
        self.obj['sequence']=4
        self.power=False
        self.assertEqual(self.receive(),'available')
        self.assertEqual(self.commands,[])

    def test_interruption_after_durable_commit(self):
        atomic=U.atomic
        def fail_prepared(path,data,*args,**kw):
            if path==self.tx.prepared:
                raise RuntimeError('simulated power cut after commit')
            return atomic(path,data,*args,**kw)
        with patch.object(U,'atomic',side_effect=fail_prepared), self.assertRaises(RuntimeError):
            self.receive()
        self.assertEqual(json.loads(self.tx.journal.read_bytes())['phase'],'committed')
        self.assertEqual(self.profile.resolve(),self.new)
        self.tx.recover()
        self.assertFalse(self.tx.journal.exists())
        self.assertTrue(self.tx.reboot_info()['rebootNeeded'])
        self.assertEqual(self.tx.sequence.read_text(),'2')
        self.assertEqual(self.tx.managed.read_text(),'["jq"]\n')
        self.reboot(self.new)
        self.assertFalse(self.tx.reboot_info()['rebootNeeded'])
        self.assertEqual(self.receive(),'current')

    def test_foreign_journal_refuses_even_signed_stable(self):
        self.tx.journal.write_text(json.dumps(dict(channel=U.CURRENT_CHANNEL, phase='prepared')))
        old=self.tx.journal.read_bytes()
        with self.assertRaises(ValueError): self.receive()
        self.assertEqual(self.tx.journal.read_bytes(),old)
        self.assertFalse(self.tx.cache.exists())

if __name__=='__main__': unittest.main()
