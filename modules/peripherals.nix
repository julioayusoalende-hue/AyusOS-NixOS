{ lib, pkgs, ... }:
let
  # One open HPLIP package for CUPS, SANE and the HP Device Manager menu.
  # Upstream HPLIP's graphical suite requires PyQt5 and the native Qt wrapper.
  # Keep the optional proprietary plugin strictly excluded.
  hp = pkgs.hplip.override { withPlugin = false; withQt5 = true; };
in {
  services.printing = {
    enable = true;
    drivers = [ hp ];
    listenAddresses = lib.mkDefault [ "localhost:631" ];
    allowFrom = lib.mkDefault [ "localhost" ];
    defaultShared = lib.mkDefault false;
    browsing = lib.mkDefault false;
    openFirewall = lib.mkDefault false;
  };
  hardware.sane = {
    enable = true;
    extraBackends = [ hp pkgs.sane-airscan ];
    openFirewall = lib.mkDefault false;
  };
  services.saned.enable = lib.mkDefault false;
  # The upstream SANE module grants local active-seat users USB scanner access
  # using uaccess; it does not require adding every user to a persistent group.
}
