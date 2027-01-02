"""Modify disposable CI harness only after exact custody checks."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
h,fixture,candidate=map(Path,sys.argv[1:]);assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=candidate,text=True).strip()=='13dc5b56f4cf8be778c2a86ef0e135d3cdb1d558'
assert subprocess.check_output(['git','rev-parse','HEAD^{tree}'],cwd=candidate,text=True).strip()=='d9adc3eea6caddfd8f50da8a7cfe37baef6c0238'
files=('guest-project.py','build_lab_bundle.py','lab_source.py','build_launcher.py','prepare_main.py','trusted_tools.py','routine_fixture.py','guest-successor.py','cleanup_plan.py','guarded_cleanup.py','guest-rollback.py')
for name in files:shutil.copyfile(fixture/name,h/name)
archive=subprocess.check_output(['git','archive','HEAD'],cwd=candidate)
assert hashlib.sha256(archive).hexdigest()=='5247984ff36b64943c311246c5448870540753d22d4418e9246adcd90bad4852'
(h/'candidate.tar').write_bytes(archive);(h/'candidate.sha256').write_text(hashlib.sha256(archive).hexdigest()+'\n')
shutil.copyfile(fixture/'run-project-native.py',h/'run-signed-native.py')
p=h/'run-first-install.py';s=p.read_text();line="        shutil.copyfile(h/'signed-lab.py',gen/'guest-tools/signed-lab.py')\n"
assert s.count(line)==1
s=s.replace(line,line+f"        for fname in {files+('candidate.tar','candidate.sha256')!r}:\n            shutil.copyfile(h/fname,gen/'guest-tools'/fname)\n")
p.write_text(s);compile(s,str(p),'exec')
print('NATIVE_PROJECT_HARNESS_ADAPTED_EXACT_CANDIDATE',hashlib.sha256(archive).hexdigest(),flush=True)
