{ config, lib, pkgs, ... }:
let
  flatpakSystem = pkgs.writeShellApplication {
    name = "ayusos-flatpak-system";
    runtimeInputs = [ pkgs.flatpak ];
    text = ''
      flatpak remote-add --system --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
      flatpak update --system --noninteractive --assumeyes
      flatpak uninstall --system --unused --noninteractive --assumeyes
    '';
  };
  flatpakUser = pkgs.writeShellApplication {
    name = "ayusos-flatpak-user";
    runtimeInputs = [ pkgs.flatpak ];
    text = ''
      # Empty user installations need no remote and no update operation.
      if [ -d "''${XDG_DATA_HOME:-$HOME/.local/share}/flatpak/repo" ]; then
        flatpak update --user --noninteractive --assumeyes
        flatpak uninstall --user --unused --noninteractive --assumeyes
      fi
    '';
  };
in {
  services.flatpak.enable = true;
  systemd.services.ayusos-flathub = {
    description = "Configurar Flathub";
    wantedBy = [ "multi-user.target" ];
    wants = [ "network-online.target" ];
    after = [ "network-online.target" ];
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${pkgs.flatpak}/bin/flatpak remote-add --system --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo";
      RemainAfterExit = true;
    };
  };
  systemd.services.ayusos-flatpak-system = {
    description = "Actualizar Flatpak y limpiar runtimes sin uso";
    wants = [ "network-online.target" ];
    after = [ "network-online.target" ];
    unitConfig.ConditionACPower = true;
    serviceConfig = {
      Type = "oneshot";
      StateDirectory = "ayusos";
      ExecStart = "${pkgs.util-linux}/bin/flock -w 300 /var/lib/ayusos/maintenance.lock ${flatpakSystem}/bin/ayusos-flatpak-system";
      Nice = 15;
      IOSchedulingClass = "idle";
    };
  };
  systemd.timers.ayusos-flatpak-system = {
    wantedBy = [ "timers.target" ];
    timerConfig = { OnCalendar = "daily"; Persistent = true; RandomizedDelaySec = "2h"; };
  };
  systemd.user.services.ayusos-flatpak-user = {
    description = "Actualizar Flatpak del usuario";
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${flatpakUser}/bin/ayusos-flatpak-user";
      Nice = 15;
    };
  };
  systemd.user.timers.ayusos-flatpak-user = {
    wantedBy = [ "timers.target" ];
    timerConfig = { OnCalendar = "daily"; Persistent = true; RandomizedDelaySec = "1h"; };
  };
}
