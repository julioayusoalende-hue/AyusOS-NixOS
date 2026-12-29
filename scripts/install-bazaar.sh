# Run once per installed system. Keep an explicit uninstall across reboots.
app=io.github.kolunmi.Bazaar
marker="$STATE_DIRECTORY/bazaar-installed"
if [[ -f "$marker" ]]; then
  exit 0
fi
if ! flatpak info --system "$app" >/dev/null 2>&1; then
  flatpak remote-add --system --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
  # GTK can stall probing Vulkan/EGL on a software-only VirtIO GPU.
  # Feature 0 is VIRTIO_GPU_F_VIRGL. Skip physical and mixed GPU setups.
  if [[ ${AYUSOS_BAZAAR_PLASMA:-0} == 1 ]]; then
    sys=${AYUSOS_SYSFS:-/sys}
    cards=("$sys"/class/drm/card[0-9]*/dev)
    features=("$sys"/bus/virtio/drivers/virtio_gpu/virtio*/features)
    if [[ ${#cards[@]} == 1 && -r ${cards[0]} && ${#features[@]} == 1 && -r ${features[0]} ]] &&
        [[ $(<"${features[0]}") == 0* ]]; then
      overrides=$(flatpak override --system --show "$app")
      if [[ $overrides != *GSK_RENDERER=* ]]; then
        flatpak override --system --env=GSK_RENDERER=cairo "$app"
      fi
    fi
  fi
  flatpak install --system --noninteractive --assumeyes flathub "$app"
  flatpak info --system "$app" >/dev/null
fi
: > "$marker"
