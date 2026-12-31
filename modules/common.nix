{ lib, pkgs, ... }:
let branding = import ../packages/branding.nix { inherit pkgs; };
in {
  # Calamares can still override the default with the selected language.
  i18n.defaultLocale = lib.mkDefault "es_ES.UTF-8";
  system.nixos.distroId = "ayusos";
  system.nixos.extraOSReleaseArgs.LOGO = "ayusos";
  system.nixos.extraOSReleaseArgs.AYUSOS_RELEASE = "RC4-DEVELOPMENT";
  imports = [ ./graphics.nix ./boot-branding.nix ./software.nix ./peripherals.nix ./flatpak.nix ./factory.nix ./avatars.nix ];
  environment.systemPackages = [ branding pkgs.papirus-icon-theme ];
  environment.pathsToLink = [ "/share/wallpapers" "/share/color-schemes" "/share/icons" "/share/plasma" ];
  programs.xwayland.enable = true;
  programs.dconf.enable = true;
  security.polkit.enable = true;
  security.pam.services.swaylock = {};
  services.gnome.gnome-keyring.enable = true;
  networking.networkmanager.enable = lib.mkDefault true;
  hardware.bluetooth.enable = lib.mkDefault true;
  security.rtkit.enable = true;
  services.pipewire = {
    enable = true;
    alsa.enable = true;
    alsa.support32Bit = true;
    pulse.enable = true;
    wireplumber.enable = true;
  };
  services.upower.enable = true;
  services.power-profiles-daemon.enable = lib.mkDefault true;
  fonts.packages = with pkgs; [ inter noto-fonts noto-fonts-color-emoji ];
}
