"""Actual Nix evaluator on disposable installed-style configurations only."""
import os
from pathlib import Path
import tempfile
import json
import subprocess
import sys
from unittest.mock import patch
import target as installer
import stage_source as S
import effective_proof as E
import project_migration as PM
import stable_files as F
from test_stage_source import archive_of

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/"stable"
CANDIDATE=HERE.parent/"epoch1-v5-candidate"
def extract(repo,rev,target):
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=repo,text=True).strip()==rev
    target.mkdir()
    raw=subprocess.check_output(["git","archive",rev],cwd=repo)
    subprocess.run(["tar","-xf","-","-C",target],input=raw,check=True)
def main():
    owner=os.geteuid()
    with tempfile.TemporaryDirectory(prefix="ayusos-native-eval-lab-") as tmp:
        root=Path(tmp);old=root/"old-src";new=root/"new-src"
        extract(BASE,"6f2a192fd2db6d0c068ed436a4efcc6824efbfb9",old)
        extract(CANDIDATE,"f0323352591a3eea89d1fe77b1a998cd3042bc13",new)
        candidate=root/"candidate";installer.copy_managed_payload(new,candidate)
        archive=archive_of(candidate); inv,contents=PM.archive_inventory(archive)
        for profile in (sys.argv[1],):
            machine=root/profile;machine.mkdir()
            with patch.object(installer,"graphics_config",return_value=""):
                installer.prepare_target(machine,profile,old)
            source=machine/"etc/nixos"
            (source/"configuration.nix").write_text("""
{ config, pkgs, ... }: {
  imports = [ ./hardware-configuration.nix ./ayusos-profile.nix ];
  boot.loader.grub.enable = true;
  boot.loader.grub.devices = [ "/dev/vda" ];
  networking.hostName = "ayusos-fixture";
  users.users.lab = { isNormalUser = true; extraGroups = [ "wheel" ]; };
  system.stateVersion = "26.11";
}
""")
            (source/"hardware-configuration.nix").write_text("""
{ ... }: {
  fileSystems."/" = { device = "/dev/vda2"; fsType = "ext4"; };
}
""")
            _,oldinv=S.inspect_tree(source,owner)
            m={"previousSourceSha256":PM.sha(PM.canonical(oldinv)),
               "targetSourceSha256":PM.sha(PM.canonical(inv)),
               "targetCatalogueSha256":PM.catalogue(inv,contents),
               "archiveSha256":PM.sha(archive),"archiveBytes":len(archive)}
            stage,proof=S.create_stage(source,source.parent,archive,{"manifest":m},owner=owner)
            v=E.compare(source,stage)
            assert set(v["effective"])==E.FIELDS
            S.verify_stage(source,stage,proof,owner=owner,phase="before")
            print("NATIVE_EFFECTIVE_PRESERVATION_PASS",profile,flush=True)
            # Actual native build of the final candidate's installed closure.
            # Sources are disposable, no publication secrets, no boot selection.
            result=root/"result"
            subprocess.run(["nix","build","--print-build-logs","--no-write-lock-file",
                "path:"+str(stage)+"#nixosConfigurations.ayusos.config.system.build.toplevel",
                "--out-link",str(result)],check=True,timeout=4200)
            closure=result.resolve(strict=True)
            assert str(closure).startswith("/nix/store/")
            assert (closure/"bin/switch-to-configuration").is_file()
            actual=F.closure_catalogue(closure,m["targetCatalogueSha256"],0)
            assert "scripts/project_operator_cli.py" in actual and "scripts/epoch_runtime.py" in actual
            assert (closure/"etc/ayusos/stable-update-public.pem").read_bytes()==(old/"config/stable-public.pem").read_bytes()
            for binary in ("ayusos-project-transition","ayusos-stable-update"):
                path=closure/"sw/bin"/binary
                assert path.is_file() and os.access(path,os.X_OK),str(path)
            print("NATIVE_FINAL_CANDIDATE_CLOSURE_PASS",profile,closure,m["targetCatalogueSha256"],flush=True)
            S.exchange_stage(source,stage,proof,owner=owner,phase="before")
            S.exchange_stage(source,stage,proof,owner=owner,phase="after")
            print("NATIVE_STAGE_ROLLBACK_PASS",profile,flush=True)
        print("NATIVE_FINAL_INSTALLED_STYLE_BUILD_PASS",flush=True)
if __name__=="__main__":main()
