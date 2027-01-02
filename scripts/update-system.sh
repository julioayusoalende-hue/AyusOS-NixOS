# Evaluated only as root in the installed system, never in the live ISO.
set -euo pipefail
test ! -e /etc/ayusos/live || exit 0
exec 9>/var/lib/ayusos/maintenance.lock
flock -n 9 || exit 0
exec python3 -I @updater@ "$@"
