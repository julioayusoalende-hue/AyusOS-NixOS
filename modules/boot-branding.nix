{ config, lib, pkgs, ... }:
let
  kde = config.services.desktopManager.plasma6.enable;
in {
  boot.loader.grub.theme = "${import ../packages/boot-art.nix { inherit pkgs; }}/installed";
  # NixOS generates English titles on each rebuild. Limit changes to our entries.
  boot.loader.grub.extraInstallCommands = lib.mkAfter ''
    ${pkgs.gnused}/bin/sed -i -E \
      -e '/^submenu "AyusOS /s/ - All configurations"/ - Todas las configuraciones"/' \
      -e '/^(menuentry|submenu) "AyusOS /s/ - Configuration ([0-9]+)/ - Configuración \1/' \
      -e '/^menuentry "AyusOS /s/ - Default"/ - Predeterminada"/' \
      /boot/grub/grub.cfg
  '';
  system.nixos.distroName = if kde then "AyusOS KDE Plasma" else "AyusOS Xfce";
  boot.loader.timeout = lib.mkDefault 5;
  environment.pathsToLink = [ "/share/locale" ];
}
