{ desktop }:
{ lib, pkgs, modulesPath, ... }:
let
  identity = builtins.fromJSON (builtins.readFile ../config/release-identity.json);
  source = lib.cleanSourceWith {
    src = ../.;
    filter = path: type: !(builtins.elem (baseNameOf path) [ ".git" "result" "__pycache__" ])
      && !(lib.hasPrefix "result-" (baseNameOf path));
  };
in {
  imports = [
    ./boot-theme.nix
    (modulesPath + "/installer/cd-dvd/installation-cd-graphical-calamares.nix")
    (../modules + "/${desktop}.nix")
  ];
  nixpkgs.overlays = [ (final: prev:
    let extension = import ../packages/calamares.nix { pkgs = prev; inherit source; };
    in {
      calamares-nixos-extensions = extension;
      calamares-nixos = (prev.calamares-nixos.override {
        calamares-nixos-extensions = extension;
      }).overrideAttrs (old: {
        patches = (old.patches or []) ++ [ ./partition-plan.patch ./calamares-es.patch ];
      });
    }) ];
  # Keep Calamares' D-Bus service and polkit actions without the KDE GUI on Xfce.
  programs.partition-manager.enable = lib.mkIf (desktop == "xfce") (lib.mkForce false);
  services.dbus.packages = lib.optional (desktop == "xfce") pkgs.kdePackages.kpmcore;
  environment.systemPackages = lib.optional (desktop == "xfce") pkgs.kdePackages.kpmcore;
  isoImage.squashfsCompression = "zstd -Xcompression-level 6";
  isoImage.edition = "ayusos-${desktop}";
  image.fileName = "AyusOS-NixOS-${identity.id}-${desktop}.iso";
  # NixOS graphical installer, online install; choose either target desktop.
  environment.etc."ayusos/live".text = "${identity.id}\n";
  systemd.services.ayusos-resume = {
    description = "Reanudar la recuperación indicada en el arranque";
    wantedBy = [ "multi-user.target" ];
    before = [ "display-manager.service" ];
    after = [ "local-fs.target" "systemd-udev-trigger.service" ];
    unitConfig.ConditionKernelCommandLine = "ayusos.resume";
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "/run/current-system/sw/bin/ayusos-factory-backend boot-resume --confirm RESTABLECER";
      TimeoutStartSec = "15min";
    };
  };
  networking.hostName = "ayusos-live";
  # The passwordless Xfce live account cannot unlock xfce4-screensaver.
  services.xserver.desktopManager.xfce.enableScreensaver = lib.mkIf (desktop == "xfce") false;
  services.displayManager.autoLogin = { enable = true; user = "nixos"; };
  users.users.nixos.description = "AyusOS Live";
  services.xserver.xkb.layout = "es";
  time.timeZone = "Europe/Madrid";
  system.stateVersion = "26.11";
  systemd.timers.ayusos-flatpak-system.enable = false;
  systemd.user.timers.ayusos-flatpak-user.enable = false;
  nix.settings.experimental-features = [ "nix-command" "flakes" ];
  environment.defaultPackages = lib.mkForce (with pkgs; [ gparted vim nano ]);
  boot.loader.timeout = 10;
}
