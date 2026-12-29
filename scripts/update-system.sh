# Evaluated only as root in the installed system, never in the live ISO.
set -euo pipefail
exec 9>/var/lib/ayusos/maintenance.lock
flock -n 9 || exit 0
source=/etc/nixos
[ -f "$source/flake.lock" ] || exit 1
# Build failures leave the installed lock and the running generation intact.
staging=$(mktemp -d /var/lib/ayusos/update.XXXXXXXX)
trap 'rm -rf -- "$staging"' EXIT
cp -a "$source/." "$staging/"
cd "$staging"
nix flake update --flake "$staging" nixpkgs
nixos-rebuild build --flake "$staging#ayusos" --no-write-lock-file
# Make the next boot select the new generation, without interrupting sessions.
nixos-rebuild boot --flake "$staging#ayusos" --no-write-lock-file
install -m 0644 "$staging/flake.lock" "$source/flake.lock.new"
mv -f "$source/flake.lock.new" "$source/flake.lock"
