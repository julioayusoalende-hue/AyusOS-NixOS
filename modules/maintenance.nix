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
  update = pkgs.writeShellApplication {
    name = "ayusos-update";
    runtimeInputs = with pkgs; [ nix nixos-rebuild coreutils util-linux python3 openssl ];
    text = builtins.replaceStrings [ "@updater@" ] [ (toString "${../scripts/update_system.py}") ]
      (builtins.readFile ../scripts/update-system.sh);
  };
in {
  options.ayusos.maintenance = {
    enable = lib.mkEnableOption "mantenimiento automático de AyusOS";
    backup = {
      repository = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = null;
        description = "Destino Restic externo o remoto. Debe configurarse antes de activar las copias externas.";
      };
      passwordFile = lib.mkOption {
        type = lib.types.str;
        default = "/var/lib/ayusos/secrets/restic-password";
        description = "Contraseña de Restic guardada fuera del almacén Nix.";
      };
      environmentFile = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = null;
        description = "Credenciales adicionales del destino, guardadas fuera del almacén Nix.";
      };
    };
  };
  config = lib.mkIf cfg.enable {
    assertions = lib.optional (channel != null) {
      assertion = lib.hasPrefix "https://" channel.url
        && lib.hasPrefix "-----BEGIN PUBLIC KEY-----" channel.publicKey
        && builtins.hashString "sha256" channel.publicKey == channel.keySha256
        && builtins.isInt channel.minSequence && channel.minSequence > 0
        && builtins.isBool (channel.autoApply or false);
      message = "Revisa la URL, clave pública y secuencia del canal RC1 TESTING.";
    };
    environment.etc = lib.optionalAttrs (channel != null) {
      "ayusos/update-public.pem".text = channel.publicKey;
      "ayusos/testing-channel.json".text = builtins.toJSON {
        inherit (channel) url keySha256 minSequence;
        autoApply = channel.autoApply or false;
      };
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
    systemd.services.ayusos-update-recover = {
      description = "Reconciliar una actualización interrumpida de AyusOS";
      wantedBy = [ "multi-user.target" ];
      before = [ "ayusos-update.service" "ayusos-cleanup.service" ];
      unitConfig.ConditionPathExists = "/var/lib/ayusos/update.json";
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
      description = "Comprobar el canal RC1 TESTING de AyusOS";
      wants = [ "network-online.target" ];
      after = [ "network-online.target" ];
      unitConfig.ConditionACPower = lib.mkIf (channel != null && (channel.autoApply or false)) true;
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
    services.restic.backups = lib.mkIf (cfg.backup.repository != null) {
      ayusos = {
        inherit (cfg.backup) repository passwordFile environmentFile;
        initialize = true;
        paths = [ "/home" "/etc/nixos" ];
        exclude = [ "/home/*/.cache" "/home/*/.local/share/Trash" ];
        timerConfig = { OnCalendar = "daily"; Persistent = true; RandomizedDelaySec = "1h"; };
        pruneOpts = [ "--keep-daily 7" "--keep-weekly 4" "--keep-monthly 6" ];
        checkOpts = [ "--read-data-subset=5%" ];
      };
    };
  };
}
