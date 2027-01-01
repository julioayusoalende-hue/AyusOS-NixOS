#!/bin/bash
# Existing source native SMB + Thunderbird test adapted only to actual stable timer.
set -euo pipefail
test "$GITHUB_ACTIONS" = true
test "$RUNNER_ENVIRONMENT" = github-hosted
source=$(realpath "$1"); desktop="$2"; out=$(realpath -m "$3")
case "$desktop" in kde|xfce);; *) exit 2;; esac
test ! -e "$out"; mkdir -m700 -p "$out"
python3 - "$source" "$out" <<'PY'
import sys,pathlib
source,out=map(pathlib.Path,sys.argv[1:])
raw=(source/'tests/rc3-native.nix').read_text()
# Keep real GUI/user auth/SMB hash and actual native test; only correct
# references to reviewed source path and disabled *stable* external feed timer.
for old,new in (('systemd.timers.ayusos-update.enable','systemd.timers.ayusos-stable-update.enable'),
                ('(../modules + "/${desktop}.nix")',f'({source}/modules + "/${{desktop}}.nix")'),
                ('../modules/maintenance.nix',f'{source}/modules/maintenance.nix')):
    assert raw.count(old)==1,old
    raw=raw.replace(old,new)
(out/'native-apps.nix').write_text(raw)
PY
expr="let f = builtins.getFlake \"path:$source\"; pkgs=f.inputs.nixpkgs.legacyPackages.x86_64-linux; in import $out/native-apps.nix { inherit pkgs; desktop=\"$desktop\"; }"
nix build --impure --expr "$expr" --print-build-logs --out-link "$out/result" 2>&1 | tee "$out/native-apps.log"
grep -F AUTHENTICATED_SMB_COPY_SHA256_PASS "$out/native-apps.log"
sha256sum "$source/tests/rc3-native.nix" "$out/native-apps.nix" "$out/native-apps.log" > "$out/OBSERVED.sha256"
