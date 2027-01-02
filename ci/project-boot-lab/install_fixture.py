"""Modify disposable CI harness only after exact custody checks."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
h,fixture,candidate=map(Path,sys.argv[1:]);assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=candidate,text=True).strip()=='be796131a70c7878f5055ee217e1d9c1fc896190'
assert subprocess.check_output(['git','rev-parse','HEAD^{tree}'],cwd=candidate,text=True).strip()=='bde30142fd9a37401d386659f4f9e4ec2c751ba1'
files=('guest-project.py','build_lab_bundle.py','lab_source.py','build_launcher.py','prepare_main.py','trusted_tools.py','routine_fixture.py','guest-successor.py','cleanup_plan.py','guarded_cleanup.py','guest-rollback.py')
for name in files:shutil.copyfile(fixture/name,h/name)
archive=subprocess.check_output(['git','archive','HEAD'],cwd=candidate)
assert hashlib.sha256(archive).hexdigest()=='068e7bef0d657c233a219482288262db84ecb1855130965c63791d3b4c087bbd'
(h/'candidate.tar').write_bytes(archive);(h/'candidate.sha256').write_text(hashlib.sha256(archive).hexdigest()+'\n')
shutil.copyfile(fixture/'run-project-native.py',h/'run-signed-native.py')
p=h/'run-first-install.py';s=p.read_text();line="        shutil.copyfile(h/'signed-lab.py',gen/'guest-tools/signed-lab.py')\n"
assert s.count(line)==1
s=s.replace(line,line+f"        for fname in {files+('candidate.tar','candidate.sha256')!r}:\n            shutil.copyfile(h/fname,gen/'guest-tools'/fname)\n")
p.write_text(s);compile(s,str(p),'exec')
print('NATIVE_PROJECT_HARNESS_ADAPTED_EXACT_CANDIDATE',hashlib.sha256(archive).hexdigest(),flush=True)
