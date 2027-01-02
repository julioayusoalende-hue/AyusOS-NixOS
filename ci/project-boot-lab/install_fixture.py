"""Modify disposable CI harness only after exact custody checks."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
h,fixture,candidate=map(Path,sys.argv[1:]);assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=candidate,text=True).strip()=='d5c0d0c6f369c4cc1f76e27e2f4ad571bca88867'
assert subprocess.check_output(['git','rev-parse','HEAD^{tree}'],cwd=candidate,text=True).strip()=='49484c2ad18f7764f70fc0a5d6656bfc4e399576'
files=('guest-project.py','build_lab_bundle.py','lab_source.py','build_launcher.py','prepare_main.py','trusted_tools.py','routine_fixture.py','guest-successor.py','cleanup_plan.py','guarded_cleanup.py','guest-rollback.py')
for name in files:shutil.copyfile(fixture/name,h/name)
archive=subprocess.check_output(['git','archive','HEAD'],cwd=candidate)
assert hashlib.sha256(archive).hexdigest()=='482e1a0ef85cfe6e4b6dceaa674df82ad1c25f3d1999e0d13027620ac8c3dda7'
(h/'candidate.tar').write_bytes(archive);(h/'candidate.sha256').write_text(hashlib.sha256(archive).hexdigest()+'\n')
shutil.copyfile(fixture/'run-project-native.py',h/'run-signed-native.py')
p=h/'run-first-install.py';s=p.read_text();line="        shutil.copyfile(h/'signed-lab.py',gen/'guest-tools/signed-lab.py')\n"
assert s.count(line)==1
s=s.replace(line,line+f"        for fname in {files+('candidate.tar','candidate.sha256')!r}:\n            shutil.copyfile(h/fname,gen/'guest-tools'/fname)\n")
p.write_text(s);compile(s,str(p),'exec')
print('NATIVE_PROJECT_HARNESS_ADAPTED_EXACT_CANDIDATE',hashlib.sha256(archive).hexdigest(),flush=True)
