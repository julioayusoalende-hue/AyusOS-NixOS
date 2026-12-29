{ lib, pkgs, ... }:
let branding = import ../packages/branding.nix { inherit pkgs; };
in {
  imports = [ ./common.nix ];
  services.desktopManager.plasma6.enable = true;
  programs.kde-pim.enable = false;
  services.displayManager.defaultSession = lib.mkDefault "plasma";
  services.displayManager.sddm = {
    enable = true;
    wayland.enable = true;
  };
  environment.systemPackages = with pkgs; [ kdePackages.kate ];
  environment.etc."xdg/kdeglobals".source = "${branding}/etc/xdg/kdeglobals";
  environment.etc."xdg/breezerc".source = "${branding}/etc/xdg/breezerc";
}
