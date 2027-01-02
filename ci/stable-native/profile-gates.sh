#!/bin/bash
# Inert until root explicitly reviews exact native adapter. First-stable
# native full diagnostic executable; missing actual gates fail at report.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
if [ "${1:-}" = --preflight ]; then
 for name in run-first-install.py run-signed-native.py adapt_rc4.py native-report.py signed-lab.py validate-installed.sh bios-preflight.py brand-runtime.sh network-guest.sh network-lab.sh network-server.sh power-test.sh native-battery.asl; do test -s "$here/$name"; done
 echo FIRST_STABLE_NATIVE_HARNESS_PRESENT_NOT_APPROVAL
 exit 0
fi
case "${1:-}" in
 --first-install-only) extra=(); shift;;
 --first-install-and-signed-sublab) extra=(--signed-sublab); shift;;
 --full-first-stable) extra=(--signed-sublab --full-gate); shift;;
 --signed-core) extra=(--signed-sublab --diagnostic-scope signed-core); shift;;
 --signed-backend) extra=(--signed-sublab --diagnostic-scope signed-backend); shift;;
 --gui-consent) extra=(--signed-sublab --diagnostic-scope gui-consent); shift;;
 --kwin-renderer) extra=(--diagnostic-scope kwin-renderer); shift;;
 --gui-native) extra=(--signed-sublab --diagnostic-scope gui); shift;;
 --lan-native) extra=(--signed-sublab --diagnostic-scope lan); shift;;
 --source) extra=(--signed-sublab --full-gate);;
 *) echo "Unsupported native lane/entrypoint; no report" >&2; exit 3;;
esac
test "$GITHUB_ACTIONS" = true
test "$RUNNER_ENVIRONMENT" = github-hosted
exec /usr/bin/python3 "$here/run-first-install.py" "${extra[@]}" "$@"
