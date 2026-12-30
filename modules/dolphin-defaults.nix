{ pkgs, ... }:
let
  trashDefaults = pkgs.writeShellApplication {
    name = "ayusos-dolphin-trash-defaults";
    runtimeInputs = [ pkgs.coreutils pkgs.kdePackages.kconfig ];
    text = builtins.readFile ../scripts/dolphin-trash-defaults.sh;
  };
in {
  # Mutable KDE XDG defaults; explicit user choices in ~/.config win.
  environment.etc."xdg/dolphinrc".source = ../config/dolphinrc;
  # KIO's trash settings are keyed per volume by absolute trash directory;
  # initialize the home volume once, before the graphical session starts.
  systemd.user.services.ayusos-dolphin-trash-defaults = {
    description = "Configurar valores iniciales de la papelera de Dolphin";
    wantedBy = [ "graphical-session-pre.target" ];
    before = [ "graphical-session-pre.target" ];
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${trashDefaults}/bin/ayusos-dolphin-trash-defaults";
    };
  };
}
