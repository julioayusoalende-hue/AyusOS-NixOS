{ config, lib, pkgs, ... }:
let
  branding = import ../packages/branding.nix { inherit pkgs; };
  identity = builtins.fromJSON (builtins.readFile ../config/release-identity.json);
in {
  # Calamares can still override the default with the selected language.
  i18n.defaultLocale = lib.mkDefault "es_ES.UTF-8";
  system.nixos.distroId = "ayusos";
  system.nixos.extraOSReleaseArgs.LOGO = "ayusos";
  system.nixos.extraOSReleaseArgs.AYUSOS_RELEASE = identity.id;
  environment.etc."ayusos/release-identity.json".text = builtins.toJSON identity;
  # This is the first stable source candidate; release remains gated.
  assertions = [{
    assertion = identity == {
      product = "AyusOS-NixOS"; id = "1.0-STABLE"; kind = "stable";
      nixosRelease = config.system.nixos.release; updateChannel = "STABLE";
    };
    message = "Identidad estable o versión de NixOS incoherente.";
  }];
  imports = [ ./graphics.nix ./boot-branding.nix ./software.nix ./peripherals.nix ./flatpak.nix ./factory.nix ./avatars.nix ];
  environment.systemPackages = [ branding pkgs.papirus-icon-theme ];
  environment.pathsToLink = [ "/share/wallpapers" "/share/color-schemes" "/share/icons" "/share/plasma" ];
  programs.xwayland.enable = true;
  programs.dconf.enable = true;
  security.polkit.enable = true;
  # The updater and factory GUI require the stock authenticated pkexec path.
  security.polkit.enablePkexecWrapper = true;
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
