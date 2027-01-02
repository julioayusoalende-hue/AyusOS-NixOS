{ lib, pkgs, ... }:
let
  branding = import ../packages/branding.nix { inherit pkgs; };
  # The penultimate tick in Plasma 6's animation speed control is 0.5.
  # Keep the imported artwork/defaults intact and layer this single new key.
  kdeglobals = pkgs.runCommand "ayusos-kdeglobals" {} ''
    test "$(grep -c '^\[KDE\]$' ${branding}/etc/xdg/kdeglobals)" -eq 1
    sed '/^\[KDE\]$/a AnimationDurationFactor=0.5' \
      ${branding}/etc/xdg/kdeglobals > "$out"
  '';
  jade = pkgs.runCommand "ayusos-sddm-jade" {} ''
    cp -rL ${pkgs.kdePackages.plasma-desktop}/share/sddm/themes/breeze "$out"
    chmod -R u+w "$out"
    cat > "$out/theme.conf.user" <<CONF
[General]
background=${../assets/quietud-de-jade/oscuro.png}
color=#102e27
type=image
showClock=true
CONF
  '';
in {
  imports = [ ./common.nix ./dolphin-defaults.nix ];
  services.desktopManager.plasma6.enable = true;
  environment.plasma6.excludePackages = [ pkgs.kdePackages.discover ];
  programs.kde-pim.enable = false;
  services.displayManager.defaultSession = lib.mkDefault "plasma";
  services.displayManager.sddm = {
    enable = true;
    wayland.enable = true;
    theme = "${jade}";
  };
  environment.systemPackages = with pkgs; [
    kdePackages.okular kdePackages.skanlite haruna
    (import ../packages/bazaar-panel.nix { inherit pkgs; })
  ];
  environment.etc."xdg/kdeglobals".source = kdeglobals;
  # Standard XDG defaults, not KConfig immutable [$i] settings.
  environment.etc."xdg/kwinrc".source = ../config/kwinrc;
  environment.etc."xdg/breezerc".source = "${branding}/etc/xdg/breezerc";
}
