import os
import tempfile
import unittest
from pathlib import Path
import json
from types import SimpleNamespace
import guarded_cleanup as G
import cleanup_plan as Q
class Guard(unittest.TestCase):
 def setUp(self):
    self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);r=Path(self.temp.name);state=r/'state';state.mkdir();roots=r/'roots';roots.mkdir()
    dep=state/'project-epoch-1';dep.mkdir();(dep/'runtime-commit').write_text('test');(dep/'runtime-commit').chmod(0o600);(dep/'receipt.json').write_text(json.dumps({'priorGeneration':'2','confirmedGeneration':'3'}));(dep/'receipt.json').chmod(0o600)
    self.tx=SimpleNamespace(state=state,gcroots=roots,journal=state/'update.json',hold=state/'hold',root_pair=[roots/'routine-old',roots/'routine-new'],local={'id':'1.0-STABLE'},profile=r/'system',owner=os.geteuid(),booted=r/'booted',resolved=lambda p:'boot')
    self.calls=[];self.auths=0;self.inv=(20,{i:('boot' if i==20 else str(i),1,i) for i in range(1,21)})
 def auth(self,*a):self.auths+=1
 def fake_run(self,args,**kw):
    self.calls.append(args)
    if args[0]=='nix-env':self.inv=(20,{k:v for k,v in self.inv[1].items() if str(k) not in args[4:]})
 def clean(self,**kw):return G.clean(self.tx,Path('/no/key'),b'',1,run=self.fake_run,auth=self.auth,require_power=lambda:None,inventory=lambda *a:self.inv,**kw)
 def test_prune_exact_then_gc_and_auth(self):
    self.assertEqual(self.clean(),'cleanup-complete');self.assertEqual(self.auths,3);self.assertEqual(self.calls[0][4:],['1','4','5','6','7','8','9','10','11','12']);self.assertEqual(self.calls[1],['nix-store','--gc']);self.assertEqual(sorted(self.inv[1]),[2,3,13,14,15,16,17,18,19,20])
 def test_pending_marker_guards(self):
    for p in (self.tx.journal,self.tx.hold,*self.tx.root_pair,self.tx.state/'project-epoch-1/runtime-next',self.tx.gcroots/'ayusos-stable-1.0-STABLE-previous'):
        p.touch();self.assertEqual(self.clean(),'cleanup-held');p.unlink()
    self.assertFalse(self.calls);self.assertEqual(self.auths,0)
 def test_missing_authentication(self):
    def fail(*a):raise ValueError('bad signature')
    self.auth=fail
    with self.assertRaisesRegex(ValueError,'bad signature'):self.clean()
    self.assertFalse(self.calls)
 def test_bad_prune_result_never_gc(self):
    self.fake_run=lambda args,**kw:self.calls.append(args)
    with self.assertRaisesRegex(ValueError,'unexpected generation deletion'):self.clean()
    self.assertEqual(len(self.calls),1)
if __name__=='__main__':unittest.main()
