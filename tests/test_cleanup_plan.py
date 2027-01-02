import unittest
import tempfile
import os
from pathlib import Path
import cleanup_plan as C
STORE='/nix/store/'+'0'*32+'-system'
class Plan(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.parent=Path(self.tmp.name);self.profile=self.parent/'system'
    for i in range(1,21):(self.parent/f'system-{i}-link').symlink_to(STORE+str(i))
    self.profile.symlink_to('system-20-link')
 def snapshot(self):return C.inventory(self.profile,os.geteuid())
 def test_eight_recent_plus_old_and_seed(self):
    snap=self.snapshot();rm,keep=C.plan(snap,2,3,STORE+'20');self.assertEqual(keep,[2,3,13,14,15,16,17,18,19,20]);self.assertEqual(rm,[1,4,5,6,7,8,9,10,11,12]);C.revalidate(snap,self.snapshot(),rm)
 def test_selected_not_booted(self):
    with self.assertRaisesRegex(ValueError,'not booted'):C.plan(self.snapshot(),2,3,STORE+'19')
 def test_missing_protected(self):
    with self.assertRaisesRegex(ValueError,'missing'):C.plan(self.snapshot(),21,22,STORE+'20')
 def test_refuse_mutation_before_gc(self):
    snap=self.snapshot();rm,_=C.plan(snap,2,3,STORE+'20');p=self.parent/'system-4-link';p.unlink();p.symlink_to(STORE+'different')
    with self.assertRaisesRegex(ValueError,'changed'):C.revalidate(snap,self.snapshot(),rm)
 def test_reject_foreign_link(self):
    p=self.parent/'system-4-link';p.unlink();p.symlink_to('/tmp/mutable')
    with self.assertRaisesRegex(ValueError,'unexpected generation target'):self.snapshot()
 def test_reject_noncanonical_name(self):
    (self.parent/'system-004-link').symlink_to(STORE)
    with self.assertRaisesRegex(ValueError,'noncanonical'):self.snapshot()
 def test_reject_regular_file(self):
    p=self.parent/'system-5-link';p.unlink();p.write_text('x')
    with self.assertRaisesRegex(ValueError,'unsafe generation'):self.snapshot()
 def test_refuse_current_deletion(self):
    snap=self.snapshot()
    with self.assertRaisesRegex(ValueError,'invalid explicit'):C.revalidate(snap,snap,[20])
if __name__=='__main__':unittest.main()
