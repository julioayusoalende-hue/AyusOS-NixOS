{ lib, pkgs, ... }:
let
  # The open HPLIP driver is sufficient for supported printers/scanners.
  # Do not embed proprietary plugins or the old Qt5 HP graphical suite.
  hp = pkgs.hplip.override { withPlugin = false; withQt5 = false; };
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
