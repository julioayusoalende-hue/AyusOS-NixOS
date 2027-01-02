"""Hosted disposable Nix profile diagnostic. Never use a real system profile.
No signing authority; proves actual numbered profile retention with exact
Nix symlink semantics and store collection only in an isolated CI runner.
"""
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
import cleanup_plan as Q

def run(*a,**kw):return subprocess.run(list(map(str,a)),check=True,**kw)

def main():
    assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
    root=Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    assert root!=Path('/') and root.is_dir()
    with tempfile.TemporaryDirectory(prefix='ayusos-native-prune-lab-',dir=root) as temp:
        t=Path(temp);profile=t/'system';paths={}
        # 14 actual distinct generation links using Nix, not fabricated
        # symlinks. The profile is in this private disposable directory.
        for n in range(1,15):
            d=t/f'payload-{n}';d.mkdir();(d/'identity').write_text(f'ayusos-prune-lab-{n}\n')
            result=run('nix-store','--add',d,capture_output=True,text=True).stdout.strip()
            assert result.startswith('/nix/store/') and Path(result).is_dir()
            paths[n]=result;run('nix-env','--profile',profile,'--set',result)
        before=Q.inventory(profile,os.geteuid())
        assert before[0]==14 and {k:v[0] for k,v in before[1].items()}==paths
        remove,keep=Q.plan(before,2,3,paths[14]);assert remove==[1,4,5,6] and keep==[2,3,7,8,9,10,11,12,13,14]
        Q.revalidate(before,Q.inventory(profile,os.geteuid()),remove)
        run('nix-env','--profile',profile,'--delete-generations',*remove)
        after=Q.inventory(profile,os.geteuid());assert after==(14,{k:before[1][k] for k in keep})
        assert profile.resolve(strict=True)==Path(paths[14])
        # Actual GC is only for the disposable runner. A real user system
        # must instead run the separately authenticated product guard.
        run('nix-store','--gc',timeout=900)
        assert Q.inventory(profile,os.geteuid())==after
        assert all(Path(paths[k]).exists() for k in keep)
        assert all(not Path(paths[k]).exists() for k in remove)
        print('NATIVE_NUMBERED_PRUNE_AND_GC_EXACT_RETENTION_PASS',flush=True)
if __name__=='__main__':main()

