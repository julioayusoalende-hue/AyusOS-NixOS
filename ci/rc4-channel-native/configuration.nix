{ config, lib, pkgs, ... }: {
  imports = [ ./hardware-configuration.nix ./ayusos-profile.nix ./lab.nix ];
  boot.loader.grub.enable = true;
  boot.loader.grub.device = "/dev/vda";
  system.stateVersion = "26.11";
  networking.hostName = "rc4-channel-lab";
  users.users.rc4lab = {
    isNormalUser = true;
    uid = 1000;
    extraGroups = [ "wheel" "networkmanager" ];
    initialPassword = "RC4-disposable-local-fixture-only";
  };
}
