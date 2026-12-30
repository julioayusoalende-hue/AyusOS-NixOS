{ config, lib, pkgs, ... }:
let
  cfg = config.ayusos.maintenance.backup;
  configured = cfg.repository != null;
  isLocal = configured && lib.hasPrefix "/" cfg.repository;
  isRemote = configured && builtins.match "(sftp|s3|rest|azure|b2|gs|swift|rclone):.+" cfg.repository != null;
  safeSecret = path: lib.hasPrefix "/" path && !(lib.hasPrefix "/nix/store/" path)
    && !(lib.hasPrefix "/home/" path) && !(lib.hasPrefix "/etc/nixos/" path);
  backend = pkgs.writeShellApplication {
    name = "ayusos-backup";
    runtimeInputs = [ pkgs.python3 pkgs.restic pkgs.util-linux ];
    text = ''exec python3 ${../scripts/backup.py} "$@"'';
  };
  settings = {
    inherit (cfg) repository mountPoint filesystemUUID passwordFile environmentFile initialize pruneManaged;
  };
  configurationId = builtins.hashString "sha256" (builtins.toJSON settings);
  configFile = pkgs.writeText "ayusos-backup-config.json" (builtins.toJSON (settings // { inherit configurationId; }));
  guide = pkgs.writeShellApplication {
    name = "ayusos-backup-guide";
    runtimeInputs = [ pkgs.python3 pkgs.zenity pkgs.util-linux ];
    text = ''exec python3 ${../scripts/backup-guide.py}'';
  };
  desktop = pkgs.makeDesktopItem {
    name = "ayusos-backup-guide";
    desktopName = "Copias de seguridad de AyusOS";
    genericName = "Copias externas cifradas";
    exec = "${guide}/bin/ayusos-backup-guide";
    icon = "document-save";
    categories = [ "System" ];
  };
in {
  options.ayusos.maintenance.backup = {
    repository = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Destino dedicado Restic local externo o remoto. Nulo desactiva todas las copias externas.";
    };
    mountPoint = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Punto de montaje persistente del volumen externo bajo /mnt. Obligatorio para repositorios locales.";
    };
    filesystemUUID = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "UUID del sistema de archivos externo confirmado por el administrador.";
    };
    passwordFile = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/ayusos/secrets/restic-password";
      description = "Archivo privado root 0600/0400, fuera del almacén Nix y de las rutas copiadas.";
    };
    environmentFile = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Archivo privado de variables de acceso permitidas para un destino remoto.";
    };
    initialize = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Autorizar expresamente la creación de un repositorio nuevo en el destino confirmado.";
    };
    pruneManaged = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Autorizar retención 7 diaria/4 semanal/6 mensual con prune solo en un repositorio dedicado, filtrando la etiqueta propia de esta instalación.";
    };
  };
  config = lib.mkIf config.ayusos.maintenance.enable {
    assertions = lib.optionals configured [
      {
        assertion = isLocal || isRemote;
        message = "Selecciona una ruta local absoluta o una URI Restic remota reconocida.";
      }
      {
        assertion = !isLocal || (cfg.mountPoint != null && cfg.filesystemUUID != null
          && lib.hasPrefix "/mnt/" cfg.mountPoint && dirOf cfg.repository == cfg.mountPoint
          && cfg.environmentFile == null);
        message = "Las copias locales requieren una carpeta directa de un montaje dedicado bajo /mnt, UUID confirmado y ningún archivo de credenciales remoto.";
      }
      {
        assertion = !isRemote || (cfg.mountPoint == null && cfg.filesystemUUID == null
          && builtins.match ".*://[^/]*:[^/]*@.*" cfg.repository == null);
        message = "En repositorios remotos no especifiques montaje, UUID ni contraseña en la URI.";
      }
      {
        assertion = safeSecret cfg.passwordFile && (cfg.environmentFile == null || safeSecret cfg.environmentFile);
        message = "Guarda las credenciales fuera del almacén Nix y las carpetas respaldadas.";
      }
    ];
    # The read-only desktop guide remains available with no backup configured.
    environment.systemPackages = [ backend guide desktop ];
    environment.etc."ayusos/backup-public.json".text = builtins.toJSON {
      enabled = configured;
      inherit configurationId;
      mode = if !configured then "disabled" else if isLocal then "local" else "remote";
      mountPoint = if isLocal then cfg.mountPoint else null;
      repository = if isLocal then cfg.repository else null;
      inherit (cfg) initialize pruneManaged;
    };
    environment.etc."ayusos/BACKUPS.md".source = ../docs/BACKUPS.md;
    systemd.services.ayusos-backup = lib.mkIf configured {
      description = "Copia externa cifrada de AyusOS";
      restartIfChanged = false;
      wants = lib.optional isRemote "network-online.target";
      after = lib.optional isRemote "network-online.target";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${backend}/bin/ayusos-backup run --config ${configFile}";
        UMask = "0077";
        PrivateTmp = true;
        NoNewPrivileges = true;
        Nice = 15;
        IOSchedulingClass = "idle";
        TimeoutStartSec = "12h";
      } // lib.optionalAttrs isLocal {
        # Restic's local backend requires no network sockets.
        RestrictAddressFamilies = [ "AF_UNIX" ];
      };
    };
    systemd.timers.ayusos-backup = lib.mkIf configured {
      wantedBy = [ "timers.target" ];
      timerConfig = { OnCalendar = "daily"; Persistent = true; RandomizedDelaySec = "1h"; };
    };
  };
}
