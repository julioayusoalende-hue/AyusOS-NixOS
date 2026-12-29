{ lib, pkgs, ... }:
let
  branding = import ../packages/branding.nix { inherit pkgs; };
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
  imports = [ ./common.nix ];
  services.desktopManager.plasma6.enable = true;
  environment.plasma6.excludePackages = [ pkgs.kdePackages.discover ];
  programs.kde-pim.enable = false;
  services.displayManager.defaultSession = lib.mkDefault "plasma";
  services.displayManager.sddm = {
    enable = true;
    wayland.enable = true;
    theme = "${jade}";
  };
  environment.systemPackages = with pkgs; [ kdePackages.okular haruna ];
  environment.etc."xdg/kdeglobals".source = "${branding}/etc/xdg/kdeglobals";
  environment.etc."xdg/breezerc".source = "${branding}/etc/xdg/breezerc";
}
