import unittest,subprocess,fcntl,json
from pathlib import Path
import test_transaction as fixture
import bootstrap as B
import hp_discovery_repair as R
class Boot(unittest.TestCase):
    sign=fixture.ChannelLab.sign
    select=fixture.ChannelLab.select
    def run_cmd(self,args,**kw):
        if args[:2]==['systemctl','daemon-reload']:
            self.commands.append(args)
            return subprocess.CompletedProcess(args,0)
        if args[:2]==['systemctl','show']:
            self.commands.append(args)
            self.assertEqual(args,['systemctl','show','ayusos-cleanup.service','--property=LoadState','--property=DropInPaths'])
            out=f'LoadState=loaded\nDropInPaths={self.b.hold}\n'
            if self.failure=='hold':out='LoadState=loaded\nDropInPaths=\n'
            return subprocess.CompletedProcess(args,0,stdout=out)
        if args[:2]==['busctl','--json=short']:
            self.commands.append(args)
            self.assertEqual(args,B.HOLD_BUS_COMMAND)
            out=json.dumps({"type":"a(sbbsi)","data":[["ConditionPathExists",False,True,B.HOLD_JOURNAL,0]]})
            if self.failure=='typed-hold':out='{"type":"a(sbbsi)","data":[]}'
            return subprocess.CompletedProcess(args,0,stdout=out)
        if args[:3]==['nix-env','--profile',self.profile] and args[-2]=='--set':
            self.commands.append(args);self.assertEqual(args[-1],str(self.old))
            (self.root/'system-3-link').symlink_to(self.old);self.select(3)
            return subprocess.CompletedProcess(args,0)
        if args==[self.old/'bin/switch-to-configuration','boot'] and not (self.root/'system-1-link').is_symlink():
            self.commands.append(args);return subprocess.CompletedProcess(args,0)
        return fixture.ChannelLab.run_cmd(self,args,**kw)
    def setUp(self):
        fixture.ChannelLab.setUp(self)
        self.lock.write_bytes(Path('installed-flake.lock').read_bytes())
        self.catalog.write_bytes(Path('managed-packages.json').read_bytes())
        self.profile_file=self.source/B.PROFILE_FILE
        self.profile_raw=b'{ config, ... }: {\n  imports = [\n    ./ayusos/modules/kde.nix\n    ./ayusos/modules/maintenance.nix\n  ];\n  # retained custom config\n}\n'
        self.profile_file.write_bytes(self.profile_raw)
        self.b=B.Bootstrap(self.r,Path.cwd())
    def test_prepare_no_printing_change(self):
        self.assertEqual(self.b.prepare(lambda:True),'bootstrap-prepared-for-voluntary-boot')
        self.assertEqual(self.profile.resolve(),self.new)
        self.assertEqual(self.booted.resolve(),self.old)
        self.assertEqual(self.module.read_bytes(),self.original)
        self.assertEqual(self.profile_file.read_bytes(),B.profile_patch(self.profile_raw))
        self.assertIn(b'# retained custom config',self.profile_file.read_bytes())
        self.assertTrue((self.source/B.MODULE_DIR/'channel_entry.py').is_file())
        self.assertTrue(self.b.owned_hold())
        self.assertIn(B.HOLD_BUS_COMMAND,self.commands)
    def test_cancel(self):
        self.assertEqual(self.b.prepare(lambda:False),'cancelled')
        self.assertEqual(self.commands,[])
        self.assertFalse(self.b.journal.exists())
    def test_lock_drift(self):
        self.lock.write_bytes(self.lock.read_bytes()+b'\n')
        with self.assertRaises(ValueError):self.b.prepare(lambda:True)
        self.assertEqual(self.commands,[])
    def test_catalog_drift(self):
        self.catalog.write_bytes(b'["jq"]\n')
        with self.assertRaises(ValueError):self.b.prepare(lambda:True)
        self.assertEqual(self.commands,[])
    def test_boot_failure_restore(self):
        self.failure='boot'
        with self.assertRaises(subprocess.CalledProcessError):self.b.prepare(lambda:True)
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertEqual(self.profile_file.read_bytes(),self.profile_raw)
        self.assertFalse((self.source/B.MODULE_DIR).exists())
        self.assertFalse(self.b.hold.exists())
        self.assertEqual(self.module.read_bytes(),self.original)
    def test_build_external_edit(self):
        self.change='hardware'
        with self.assertRaises(ValueError):self.b.prepare(lambda:True)
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertEqual(self.profile_file.read_bytes(),self.profile_raw)
    def test_manual_rollback(self):
        self.b.prepare(lambda:True)
        self.assertEqual(self.b.recover(),'bootstrap-restored')
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertEqual(self.profile_file.read_bytes(),self.profile_raw)
        self.assertFalse((self.source/B.MODULE_DIR).exists())
        self.assertFalse(self.b.hold.exists())
    def test_recover_new_boot(self):
        self.b.prepare(lambda:True)
        self.booted.unlink();self.booted.symlink_to(self.new)
        self.bootid.write_text('20000000-1111-2222-3333-444444444444')
        self.b.hold.unlink() # runtime mask vanishes at reboot
        self.assertEqual(self.b.recover(),'bootstrap-booted-confirmed')
        self.assertEqual(json.loads(self.b.record.read_bytes())['phase'],'confirmed')
        self.assertEqual(self.profile.resolve(),self.new)
    def test_old_generation_outside_retention_refused(self):
        for i in range(3,10):(self.root/f'system-{i}-link').symlink_to(self.new)
        with self.assertRaises(ValueError):self.b.prepare(lambda:True)
        self.assertEqual(self.commands,[])
        self.assertFalse(self.b.hold.exists())
    def test_preexisting_mask_never_removed(self):
        self.b.hold.parent.mkdir();self.b.hold.write_bytes(b'OTHER')
        with self.assertRaises(ValueError):self.b.prepare(lambda:True)
        self.assertEqual(self.commands,[])
        self.assertTrue(self.b.hold.exists())
    def test_systemd_does_not_load_hold_refuses_before_mutation(self):
        self.failure='hold'
        with self.assertRaises(ValueError):self.b.prepare(lambda:True)
        self.assertEqual(self.profile_file.read_bytes(),self.profile_raw)
        self.assertEqual(self.module.read_bytes(),self.original)
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertEqual(json.loads(self.b.record.read_bytes())['phase'],'restored')
        # Ambiguous planned hold is left until reboot, rather than silently removed.
        self.assertTrue(self.b.hold.exists())
    def test_shared_lock_blocks_bootstrap(self):
        lock=self.state/'maintenance.lock';lock.touch()
        with lock.open('r+') as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):self.b.prepare(lambda:True)
        self.assertEqual(self.commands,[])
    def test_prior_link_removed_explicit_recovery(self):
        self.b.prepare(lambda:True)
        (self.root/'system-1-link').unlink()
        self.assertEqual(self.b.recover(),'bootstrap-restored')
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertTrue((self.root/'system-3-link').is_symlink())
    def test_selected_original_link_pruned_recovers_from_root(self):
        self.b.prepare(lambda:True)
        self.select(1);(self.root/'system-1-link').unlink()
        self.assertEqual(self.b.recover(),'bootstrap-restored')
        self.assertEqual(self.profile.resolve(),self.old)
    def test_confirm_new_boot_missing_prior_refuses(self):
        self.b.prepare(lambda:True)
        (self.root/'system-1-link').unlink()
        self.booted.unlink();self.booted.symlink_to(self.new)
        self.bootid.write_text('20000000-1111-2222-3333-444444444444')
        self.b.hold.unlink()
        with self.assertRaises(ValueError):self.b.recover()
        self.assertEqual(json.loads(self.b.record.read_bytes())['phase'],'committed')

    def test_typed_hold_failure_restores_without_source_mutation(self):
        self.failure='typed-hold'
        with self.assertRaises(ValueError):self.b.prepare(lambda:True)
        self.assertEqual(self.profile_file.read_bytes(),self.profile_raw)
        self.assertEqual(self.module.read_bytes(),self.original)
        self.assertEqual(self.profile.resolve(),self.old)
        self.assertFalse((self.source/B.MODULE_DIR).exists())
        self.assertEqual(json.loads(self.b.record.read_bytes())['phase'],'restored')
        self.assertTrue(self.b.hold.exists())
    def test_observed_typed_condition_all_tristates(self):
        status=f'LoadState=loaded\nDropInPaths={self.b.hold}\n'
        for tristate in (-1,0,1):
            with self.subTest(tristate=tristate):
                B.hold_confirmed(status,json.dumps({"type":"a(sbbsi)","data":[["ConditionPathExists",False,True,B.HOLD_JOURNAL,tristate]]}),self.b.hold)
    def test_typed_condition_rejects_malformed_and_ambiguous(self):
        status=f'LoadState=loaded\nDropInPaths={self.b.hold}\n'
        row=["ConditionPathExists",False,True,B.HOLD_JOURNAL,0]
        def doc(rows,typ='a(sbbsi)'):return json.dumps({"type":typ,"data":rows})
        invalid=['', 'x'*8193, '{', '[]','{"type":"a(sbbsi)","type":"a(sbbsi)","data":[]}', doc([row],'s'),doc([]),doc([row,row]),doc([row,["ConditionPathExists",False,False,B.HOLD_JOURNAL,0]]),doc([row,["ConditionPathExists",True,True,"/other",0]]),doc([["ConditionPathExists",False,True,"/wrong",0]]),doc([["ConditionPathExists",False,False,B.HOLD_JOURNAL,0]]),doc([["ConditionPathExists",True,True,B.HOLD_JOURNAL,0]]),doc([["ConditionPathExists",0,True,B.HOLD_JOURNAL,0]]),doc([["ConditionPathExists",False,1,B.HOLD_JOURNAL,0]]),doc([["ConditionPathExists",False,True,B.HOLD_JOURNAL,False]]),doc([["ConditionPathExists",False,True,B.HOLD_JOURNAL,2]]),doc([["ConditionPathExists",False,True,B.HOLD_JOURNAL,0.0]]),doc([["ConditionPathExists",False,True,B.HOLD_JOURNAL]]),doc([["ConditionOther",False,True,B.HOLD_JOURNAL,0]]),doc([None]),doc({"row":row})]
        for n,value in enumerate(invalid):
            with self.subTest(n=n),self.assertRaises(ValueError):B.hold_confirmed(status,value,self.b.hold)
        valid=doc([row])
        for bad in ('', 'LoadState=masked\nDropInPaths='+str(self.b.hold), 'LoadState=loaded\nDropInPaths=/other', status+'LoadState=loaded\n',status+'Unexpected=1\n',f'LoadState=loaded\nDropInPaths={self.b.hold} {self.b.hold}\n'):
            with self.subTest(status=bad),self.assertRaises(ValueError):B.hold_confirmed(bad,valid,self.b.hold)
if __name__=='__main__':unittest.main(verbosity=2)
