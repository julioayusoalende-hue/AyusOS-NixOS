#!/bin/bash
# Actual previously proven NixOS test, same exact candidate module and nixpkgs.
# Diagnostic only: this constructs separate client/printer VMs, not the ISO.
set -euo pipefail
test "$GITHUB_ACTIONS" = true
test "$RUNNER_ENVIRONMENT" = github-hosted
source=$(realpath "$1"); out=$(realpath -m "$2"); here="$(cd "$(dirname "$0")" && pwd)"
test "$(git hash-object "$here/prior-printing-headless.nix")" = ab0646b06c527ae33ff0e07bf5f0e23140684aac
test ! -e "$out"; mkdir -m700 -p "$out"
# Source must have been verified by caller/ci before execution; import only
# actual candidate module, never historical printing repair substitution.
expr="let f = builtins.getFlake \"path:$source\"; pkgs = f.inputs.nixpkgs.legacyPackages.x86_64-linux; in import $here/prior-printing-headless.nix { inherit pkgs; candidateModule = $source/modules/peripherals.nix; }"
nix build --impure --expr "$expr" --print-build-logs --out-link "$out/result" 2>&1 | tee "$out/native-printing.log"
grep -F AYUSOS_MINIMAL_NATIVE_DISCOVERY_AND_PRINT_PASS "$out/native-printing.log"
sha256sum "$source/modules/peripherals.nix" "$source/flake.lock" "$out/native-printing.log" > "$out/OBSERVED.sha256"
