{ config, lib, pkgs, ... }:
let
  cfg = config.ayusos.maintenance;
  channel = builtins.fromJSON (builtins.readFile ../config/testing-channel.json);
  stableChannel = builtins.fromJSON (builtins.readFile ../config/stable-channel.json);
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
  stablePublic = builtins.readFile ../config/stable-public.pem;
  sourcePaths = builtins.fromJSON (builtins.readFile ../config/stable-source-paths.json);
  sourceCatalogue = builtins.listToAttrs (map (name: {
    inherit name; value = builtins.hashFile "sha256" (../. + "/${name}");
  }) sourcePaths);
  stableSource = pkgs.runCommand "ayusos-stable-update-source" {} ''
    mkdir -p "$out"
    cp ${../scripts/epoch_runtime.py} "$out/epoch_runtime.py"
    cp ${../scripts/project_legacy_update.py} "$out/project_legacy_update.py"
    cp ${../scripts/native_preflight.py} "$out/native_preflight.py"
    cp ${../scripts/stage_source.py} "$out/stage_source.py"
    cp ${../scripts/profile_adapter.py} "$out/profile_adapter.py"
    cp ${../scripts/project_seed.py} "$out/project_seed.py"
    cp ${../scripts/project_operator.py} "$out/project_operator.py"
    cp ${../scripts/project_operator_cli.py} "$out/project_operator_cli.py"
    cp ${../scripts/project_plan.py} "$out/project_plan.py"
    cp ${../scripts/project_evidence.py} "$out/project_evidence.py"
    cp ${../scripts/project_journal.py} "$out/project_journal.py"
    cp ${../scripts/project_migration.py} "$out/project_migration.py"
    cp ${../scripts/public_bridge.py} "$out/public_bridge.py"
    cp ${../scripts/effective_proof.py} "$out/effective_proof.py"
    cp ${../scripts/stable_update.py} "$out/stable_update.py"
    cp ${../scripts/stable_policy.py} "$out/stable_policy.py"
    cp ${../scripts/stable_files.py} "$out/stable_files.py"
    cp ${../scripts/stable_index.py} "$out/stable_index.py"
    cp ${../scripts/update_system.py} "$out/update_system.py"
  '';
  projectTransition = pkgs.writeShellApplication {
    name = "ayusos-project-transition";
    runtimeInputs = with pkgs; [ nix nixos-rebuild coreutils util-linux python3 openssl systemd ];
    text = ''exec ${pkgs.python3}/bin/python3 -I -B -c 'import sys,runpy;sys.path.insert(0,"'"${stableSource}"'");runpy.run_module("project_operator_cli",run_name="__main__")' "$@"'';
  };
  stableUpdate = pkgs.writeShellApplication {
    name = "ayusos-stable-update";
    runtimeInputs = with pkgs; [ nix nixos-rebuild coreutils util-linux python3 openssl systemd ];
    text = ''exec ${pkgs.python3}/bin/python3 -I -B -c 'import sys,runpy;sys.path.insert(0,"'"${stableSource}"'");runpy.run_module("stable_update",run_name="__main__")' "$@"'';
  };
in {
  imports = [ ./backup.nix (import ./stable-gui.nix { inherit stableUpdate; }) ];
  options.ayusos.maintenance = {
    enable = lib.mkEnableOption "mantenimiento automático de AyusOS";
    autoApply = lib.mkOption {
      type = lib.types.bool;
      default = stableChannel.autoApply;
      description = "Preparar automáticamente revisiones firmadas, aprobadas y compatibles. No reinicia el equipo.";
    };

  };
  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = channel == null
        && stableChannel.schemaVersion == 4 && stableChannel.product == "AyusOS-NixOS"
        && stableChannel.productRelease == "1.0-STABLE" && stableChannel.nixosRelease == config.system.nixos.release
        && stableChannel.channel == "STABLE"
        && stableChannel.url == "https://raw.githubusercontent.com/julioayusoalende-hue/AyusOS-NixOS/stable-channel"
        && stableChannel.keySha256 == "f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c"
        && builtins.hashString "sha256" stablePublic == stableChannel.keySha256
        && builtins.isInt stableChannel.minSequence && stableChannel.minSequence > 0
        && builtins.isInt stableChannel.minEdgeSequence && stableChannel.minEdgeSequence > 0;
      message = "Canal estable o identidad de confianza no admitida.";
    } {
      assertion = sourcePaths == lib.unique (lib.sort builtins.lessThan sourcePaths)
        && builtins.all (name: builtins.match "(assets|config|modules|packages|scripts)/[A-Za-z0-9_./+ -]+" name != null
         && !(builtins.elem ".." (lib.splitString "/" name))) sourcePaths;
      message = "Inventario gestionado no admitido.";
    }];
    environment.etc = {
      "ayusos/stable-update-public.pem".text = stablePublic;
      "ayusos/stable-channel.json".text = builtins.toJSON (stableChannel // { autoApply = cfg.autoApply; });
      "ayusos/stable-managed-source.json".text = builtins.toJSON sourceCatalogue;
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
        ExecStart = "${pkgs.util-linux}/bin/flock -w 300 /var/lib/ayusos/maintenance.lock ${bazaar}/bin/ayusos-install-bazaar";
        Restart = "on-failure";
        RestartSec = "5min";
        TimeoutStartSec = "1h";
        Nice = 15;
      };
    };
    # Calamares uses this same target system package; the timer retries
    # only unfinished provisioning. The live profile does not import it.
    environment.systemPackages = [ defaultFlatpaks pendingFlatpaks stableUpdate projectTransition ];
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
        ExecStart = "${pkgs.util-linux}/bin/flock -w 300 /var/lib/ayusos/maintenance.lock ${defaultFlatpaks}/bin/ayusos-install-default-flatpaks";
        Restart = "on-failure";
        RestartSec = "5min";
        TimeoutStartSec = "1h";
        Nice = 15;
      };
    };
    systemd.services.ayusos-stable-update-recover = {
      description = "Reconciliar una actualización estable interrumpida";
      wantedBy = [ "multi-user.target" ];
      before = [ "ayusos-stable-update.service" "ayusos-stable-check.service" "ayusos-cleanup.service" ];
      unitConfig.ConditionPathExists = "/etc/ayusos/stable-channel.json";
      serviceConfig = { Type = "oneshot"; ExecStart = "${stableUpdate}/bin/ayusos-stable-update --recover"; };
    };
    systemd.services.ayusos-stable-update = {
      onFailure = [ "ayusos-stable-update-recover.service" ];
      unitConfig.ConditionPathExists = [ "/etc/ayusos/stable-update-public.pem" "/etc/ayusos/stable-channel.json" "!/etc/ayusos/live" ];
      description = "Comprobar y preparar revisiones estables de AyusOS";
      wants = [ "network-online.target" ];
      after = [ "network-online.target" "ayusos-stable-update-recover.service" ];
      serviceConfig = {
        Type = "oneshot"; ExecStart = "${stableUpdate}/bin/ayusos-stable-update";
        Nice = 15; IOSchedulingClass = "idle"; TimeoutStartSec = "3h";
      };
    };
    systemd.services.ayusos-stable-check = {
      unitConfig.ConditionPathExists = [ "/etc/ayusos/stable-channel.json" "!/etc/ayusos/live" ];
      description = "Comprobar disponibilidad de revisiones estables sin aplicarlas";
      wants = [ "network-online.target" ]; after = [ "network-online.target" "ayusos-stable-update-recover.service" ];
      serviceConfig = { Type = "oneshot"; ExecStart = "${stableUpdate}/bin/ayusos-stable-update --check-only"; TimeoutStartSec = "10min"; };
    };
    systemd.timers.ayusos-stable-update = {
      wantedBy = [ "timers.target" ];
      timerConfig = { OnCalendar = "daily"; Persistent = true; RandomizedDelaySec = "2h"; };
    };
    systemd.services.ayusos-cleanup = {
      description = "Limpiar el almacén conservando ocho generaciones";
      serviceConfig = { Type = "oneshot"; Nice = 19; IOSchedulingClass = "idle"; };
      path = [ pkgs.nix pkgs.util-linux ];
      script = ''
        exec 9>/var/lib/ayusos/maintenance.lock
        flock -n 9 || exit 0
        # Epoch 1 LAB: no pruning even if marker, proof or roots disappear.
        exit 0
        test ! -e /var/lib/ayusos/update.json && test ! -L /var/lib/ayusos/update.json || exit 0
        # Uncommitted/unknown transaction or missing marker with surviving roots: preserve.
        test ! -e /var/lib/ayusos/stable-protected.json && test ! -L /var/lib/ayusos/stable-protected.json || exit 0
        test ! -e /nix/var/nix/gcroots/ayusos-stable-1.0-STABLE-previous && test ! -L /nix/var/nix/gcroots/ayusos-stable-1.0-STABLE-previous || exit 0
        test ! -e /nix/var/nix/gcroots/ayusos-stable-1.0-STABLE-candidate && test ! -L /nix/var/nix/gcroots/ayusos-stable-1.0-STABLE-candidate || exit 0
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
