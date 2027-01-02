# Provision the selected official Flathub apps once per installed system.
# A successful app has its own persistent marker, so a failed second app never
# resurrects a first app that the user deliberately uninstalls.
apps=(org.qbittorrent.qBittorrent org.kde.isoimagewriter)
complete="$STATE_DIRECTORY/default-flatpaks-installed"
pending="$STATE_DIRECTORY/default-flatpaks-pending"
if [[ -f "$complete" ]]; then
  rm -f -- "$pending"
  exit 0
fi
: > "$pending"
failed=0
for app in "${apps[@]}"; do
  marker="$STATE_DIRECTORY/default-flatpak-$app-installed"
  if [[ -f "$marker" ]]; then
    continue
  fi
  if ! flatpak info --system "$app" >/dev/null 2>&1; then
    if ! flatpak remote-add --system --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo; then
      failed=1
      continue
    fi
    # Do not install from an unrelated remote named flathub or relax its GPG
    # checks. Keep manual remote preferences intact and retry safely if changed.
    if ! remotes=$(flatpak remotes --system --columns=name,url,options); then
      failed=1
      continue
    fi
    if ! awk '$1 == "flathub" && ($2 == "https://dl.flathub.org/repo/" || $2 == "https://dl.flathub.org/repo") && $0 !~ /no-gpg-verify/ { found=1 } END { exit !found }' <<< "$remotes"; then
      printf 'Flathub no es el repositorio oficial verificado; no se instalará %s.\n' "$app" >&2
      failed=1
      continue
    fi
    if ! flatpak install --system --noninteractive --assumeyes flathub "$app"; then
      failed=1
      continue
    fi
    if ! flatpak info --system "$app" >/dev/null 2>&1; then
      failed=1
      continue
    fi
  fi
  : > "$marker"
done
if [[ "$failed" == 1 ]]; then
  exit 1
fi
: > "$complete"
rm -f -- "$pending"
