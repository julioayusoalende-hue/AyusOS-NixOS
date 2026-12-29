{ config, lib, pkgs, ... }:
let
  cfg = config.ayusos.maintenance;
  isBtrfs = (config.fileSystems."/".fsType or "") == "btrfs";
  update = pkgs.writeShellApplication {
    name = "ayusos-update";
    runtimeInputs = with pkgs; [ nix nixos-rebuild coreutils util-linux ];
    text = builtins.readFile ../scripts/update-system.sh;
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
    systemd.services.ayusos-update = {
      description = "Preparar la siguiente generación de AyusOS";
      wants = [ "network-online.target" ];
      after = [ "network-online.target" ];
      unitConfig.ConditionACPower = true;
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
