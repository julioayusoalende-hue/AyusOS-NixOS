# KIO 6.32 stores preferences in ktrashrc, under the actual trash directory
# path. The default home trash is $XDG_DATA_HOME/Trash (per user).
# Never amend an existing ktrashrc: the user may have chosen other settings.
set -eu
umask 077
case "${XDG_CONFIG_HOME:-}" in
  /*) config_dir=$XDG_CONFIG_HOME ;;
  *) config_dir=$HOME/.config ;;
esac
case "${XDG_DATA_HOME:-}" in
  /*) data_dir=$XDG_DATA_HOME ;;
  *) data_dir=$HOME/.local/share ;;
esac
# Qt normalizes redundant components of XDG paths. Do not resolve symlinks.
config_dir=$(realpath -ms -- "$config_dir")
trash_dir=$(realpath -ms -- "$data_dir/Trash")
config_file=$config_dir/ktrashrc
if [ -e "$config_file" ] || [ -L "$config_file" ]; then
  exit 0
fi
mkdir -p -- "$config_dir"
tmp=$(mktemp -- "$config_dir/.ayusos-ktrashrc.XXXXXX")
trap 'rm -f -- "$tmp"' EXIT
# Write to a private temporary file with KConfig's native group/key escaping.
write_key() {
  kwriteconfig6 --file "$tmp" --group "$trash_dir" --key "$1" "$2"
}
write_key UseTimeLimit false
write_key Days 7
write_key UseSizeLimit true
write_key Percent 0.01
write_key LimitReachedAction 0
chmod 0600 -- "$tmp"
# Publish atomically only if no other process has created the user's file.
if ! ln -T -- "$tmp" "$config_file"; then
  if [ -e "$config_file" ] || [ -L "$config_file" ]; then
    exit 0
  fi
  exit 1
fi
