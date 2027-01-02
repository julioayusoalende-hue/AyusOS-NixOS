"""Modify disposable CI harness only after exact custody checks."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
h,fixture,candidate=map(Path,sys.argv[1:]);assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=candidate,text=True).strip()=='f0323352591a3eea89d1fe77b1a998cd3042bc13'
assert subprocess.check_output(['git','rev-parse','HEAD^{tree}'],cwd=candidate,text=True).strip()=='f58077ab9589e380ec65444ab6daecd7973d8b5a'
files=('guest-project.py','build_lab_bundle.py','lab_source.py','build_launcher.py','prepare_main.py','trusted_tools.py')
for name in files:shutil.copyfile(fixture/name,h/name)
archive=subprocess.check_output(['git','archive','HEAD'],cwd=candidate)
assert hashlib.sha256(archive).hexdigest()=='94ef20e1aec3437faf14514ee0818bae71d06ea2361efc449800afa884599515'
(h/'candidate.tar').write_bytes(archive);(h/'candidate.sha256').write_text(hashlib.sha256(archive).hexdigest()+'\n')
shutil.copyfile(fixture/'run-project-native.py',h/'run-signed-native.py')
p=h/'run-first-install.py';s=p.read_text();line="        shutil.copyfile(h/'signed-lab.py',gen/'guest-tools/signed-lab.py')\n"
assert s.count(line)==1
s=s.replace(line,line+f"        for fname in {files+('candidate.tar','candidate.sha256')!r}:\n            shutil.copyfile(h/fname,gen/'guest-tools'/fname)\n")
p.write_text(s);compile(s,str(p),'exec')
print('NATIVE_PROJECT_HARNESS_ADAPTED_EXACT_CANDIDATE',hashlib.sha256(archive).hexdigest(),flush=True)
