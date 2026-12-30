{ config, lib, pkgs, ... }:
let
  cfg = config.ayusos.maintenance;
  channel = builtins.fromJSON (builtins.readFile ../config/testing-channel.json);
  isBtrfs = (config.fileSystems."/".fsType or "") == "btrfs";
  bazaar = pkgs.writeShellApplication {
    name = "ayusos-install-bazaar";
    runtimeInputs = [ pkgs.flatpak ];
    text = lib.optionalString config.services.desktopManager.plasma6.enable ''
      export AYUSOS_BAZAAR_PLASMA=1
    '' + builtins.readFile ../scripts/install-bazaar.sh;
  };
  defaultFlatpaks = pkgs.writeShellApplication {
    name = "ayusos-install-default-flatpaks";
    runtimeInputs = [ pkgs.flatpak pkgs.gawk pkgs.coreutils ];
    text = builtins.readFile ../scripts/install-default-flatpaks.sh;
  };
  pendingFlatpaks = pkgs.writeShellApplication {
    name = "ayusos-default-flatpaks-notice";
    runtimeInputs = [ pkgs.libnotify pkgs.coreutils ];
    text = ''
      if [[ ! -f /var/lib/ayusos/default-flatpaks-pending || -f /var/lib/ayusos/default-flatpaks-installed ]]; then
        exit 0
      fi
      cache="''${XDG_CACHE_HOME:-$HOME/.cache}/ayusos"
      mkdir -p -- "$cache"
      if [[ ! -f "$cache/default-flatpaks-pending-notified" ]]; then
        if notify-send --app-name=AyusOS "Aplicaciones Flatpak pendientes" "qBittorrent e ISO Image Writer se descargarán al recuperar la conexión. No tienes que hacer nada."; then
          : > "$cache/default-flatpaks-pending-notified"
        fi
      fi
    '';
  };
  update = pkgs.writeShellApplication {
    name = "ayusos-update";
    runtimeInputs = with pkgs; [ nix nixos-rebuild coreutils util-linux python3 openssl systemd ];
    text = builtins.replaceStrings [ "@updater@" ] [ (toString "${../scripts/update_system.py}") ]
      (builtins.readFile ../scripts/update-system.sh);
  };
in {
  imports = [ ./update-notifications.nix ./backup.nix ];
  options.ayusos.maintenance = {
    enable = lib.mkEnableOption "mantenimiento automático de AyusOS";
    autoApply = lib.mkOption {
      type = lib.types.bool;
      default = channel != null && (channel.autoApply or false);
      description = "Preparar automáticamente revisiones firmadas, aprobadas y compatibles. No reinicia el equipo.";
    };

  };
  config = lib.mkIf cfg.enable {
    assertions = lib.optional (channel != null) {
      assertion = lib.hasPrefix "https://" channel.url
        && lib.hasPrefix "-----BEGIN PUBLIC KEY-----" channel.publicKey
        && builtins.hashString "sha256" channel.publicKey == channel.keySha256
        && builtins.isInt channel.minSequence && channel.minSequence > 0
        && builtins.isBool (channel.autoApply or false)
        && builtins.elem channel.channel [ "RC3-TESTING" ];
      message = "Revisa la identidad, URL, clave pública y secuencia del canal RC3 TESTING.";
    };
    environment.etc = lib.optionalAttrs (channel != null) {
      "ayusos/update-public.pem".text = channel.publicKey;
      "ayusos/testing-channel.json".text = builtins.toJSON {
        inherit (channel) channel url keySha256 minSequence;
        autoApply = cfg.autoApply;
      };
    } // {
      "xdg/autostart/ayusos-default-flatpaks-notice.desktop".text = ''
        [Desktop Entry]
        Type=Application
        Name=Estado de aplicaciones Flatpak
        Exec=${pendingFlatpaks}/bin/ayusos-default-flatpaks-notice
        NoDisplay=true
      '';
    };
    nix.settings.experimental-features = [ "nix-command" "flakes" ];
    nix.settings.auto-optimise-store = true;
    nix.settings.min-free = 1024 * 1024 * 1024;
    nix.settings.max-free = 3 * 1024 * 1024 * 1024;
    services.fstrim.enable = true;
    services.journald.settings.Journal = { SystemMaxUse = "300M"; MaxRetentionSec = "14day"; };
    systemd.tmpfiles.rules = [
      "d /var/lib/ayusos 0755 root root -"
      "d /var/lib/ayusos/secrets 0700 root root -"
    ];
    # Only installed profiles import maintenance. Never block graphical login.
    systemd.timers.ayusos-bazaar = {
      wantedBy = [ "timers.target" ];
      timerConfig.OnBootSec = "45s";
    };
    systemd.services.ayusos-bazaar = {
      description = "Instalar Bazaar desde Flathub";
      wants = [ "network-online.target" ];
      after = [ "network-online.target" "ayusos-flathub.service" "ayusos-flatpak-system.service" ];
      unitConfig.ConditionPathExists = "!/var/lib/ayusos/bazaar-installed";
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "ayusos";
        ExecStart = "${bazaar}/bin/ayusos-install-bazaar";
        Restart = "on-failure";
        RestartSec = "5min";
        TimeoutStartSec = "1h";
        Nice = 15;
      };
    };
    # Calamares uses this same target system package; the timer retries
    # only unfinished provisioning. The live profile does not import it.
    environment.systemPackages = [ defaultFlatpaks pendingFlatpaks ];
    # Keep provision separate from Bazar: it may already be installed or removed.
    # No live download, no graphical-login dependency, retry missed installs.
    systemd.timers.ayusos-default-flatpaks = {
      wantedBy = [ "timers.target" ];
      timerConfig.OnBootSec = "60s";
    };
    systemd.services.ayusos-default-flatpaks = {
      description = "Instalar qBittorrent e ISO Image Writer desde Flathub";
      wants = [ "network-online.target" ];
      after = [ "network-online.target" "ayusos-flathub.service" "ayusos-bazaar.service" "ayusos-flatpak-system.service" ];
      unitConfig.ConditionPathExists = "!/var/lib/ayusos/default-flatpaks-installed";
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "ayusos";
        ExecStart = "${defaultFlatpaks}/bin/ayusos-install-default-flatpaks";
        Restart = "on-failure";
        RestartSec = "5min";
        TimeoutStartSec = "1h";
        Nice = 15;
      };
    };
    systemd.services.ayusos-update-recover = {
      description = "Reconciliar una actualización interrumpida de AyusOS";
      wantedBy = [ "multi-user.target" ];
      before = [ "ayusos-update.service" "ayusos-cleanup.service" ];
      unitConfig.ConditionPathExists = "/etc/ayusos/testing-channel.json";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${update}/bin/ayusos-update --recover";
      };
    };
    systemd.services.ayusos-update = {
      onFailure = [ "ayusos-update-recover.service" ];
      unitConfig.ConditionPathExists = [
        "/etc/ayusos/update-public.pem"
        "/etc/ayusos/testing-channel.json"
      ];
      description = "Comprobar y preparar actualizaciones del canal RC3 TESTING de AyusOS";
      wants = [ "network-online.target" ];
      after = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${update}/bin/ayusos-update";
        Nice = 15;
        IOSchedulingClass = "idle";
        TimeoutStartSec = "3h";
      };
    };
    systemd.timers.ayusos-update = {
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = "daily";
        Persistent = true;
        RandomizedDelaySec = "2h";
      };
    };
    systemd.services.ayusos-cleanup = {
      description = "Limpiar el almacén conservando ocho generaciones";
      serviceConfig = { Type = "oneshot"; Nice = 19; IOSchedulingClass = "idle"; };
      path = [ pkgs.nix pkgs.util-linux ];
      script = ''
        exec 9>/var/lib/ayusos/maintenance.lock
        flock -n 9 || exit 0
        test ! -e /var/lib/ayusos/update.json || exit 1
        nix-env --profile /nix/var/nix/profiles/system --delete-generations +8
        nix-store --gc
      '';
    };
    systemd.timers.ayusos-cleanup = {
      wantedBy = [ "timers.target" ];
      timerConfig = { OnCalendar = "weekly"; Persistent = true; RandomizedDelaySec = "2h"; };
    };
    services.btrfs.autoScrub = lib.mkIf isBtrfs {
      enable = true;
      interval = "monthly";
      fileSystems = [ "/" ];
    };
    services.snapper = lib.mkIf isBtrfs {
      snapshotInterval = "hourly";
      cleanupInterval = "daily";
      configs = {
        root = {
          SUBVOLUME = "/";
          TIMELINE_CREATE = true;
          TIMELINE_CLEANUP = true;
          TIMELINE_LIMIT_HOURLY = 6;
          TIMELINE_LIMIT_DAILY = 7;
          TIMELINE_LIMIT_WEEKLY = 4;
          TIMELINE_LIMIT_MONTHLY = 0;
        };
        home = {
          SUBVOLUME = "/home";
          TIMELINE_CREATE = true;
          TIMELINE_CLEANUP = true;
          TIMELINE_LIMIT_HOURLY = 12;
          TIMELINE_LIMIT_DAILY = 7;
          TIMELINE_LIMIT_WEEKLY = 4;
          TIMELINE_LIMIT_MONTHLY = 0;
        };
      };
    };

  };
}
