{ config, lib, pkgs, ... }:
let
  kde = config.services.desktopManager.plasma6.enable;
  # Breeze uses KI18n, which looks in XDG_DATA_DIRS, outside the QML theme.
  # Plasma already exports these catalogs. Xfce only needs the greeter domain.
  translations = pkgs.runCommand "ayusos-sddm-translations" {} ''
    cd ${pkgs.kdePackages.plasma-desktop}
    for catalog in share/locale/*/LC_MESSAGES/plasma-desktop-sddm-theme.mo; do
      install -Dm644 "$catalog" "$out/$catalog"
    done
    test -s "$out/share/locale/es/LC_MESSAGES/plasma-desktop-sddm-theme.mo"
  '';
  jade = pkgs.runCommand "ayusos-sddm-jade" {} ''
    cp -rL ${pkgs.kdePackages.plasma-desktop}/share/sddm/themes/breeze "$out"
    chmod -R u+w "$out"
    cat > "$out/theme.conf.user" <<CONF
[General]
background=${../assets/quietud-de-jade/oscuro.png}
color=#102e27
type=image
showClock=true
CONF
  '';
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
  environment.systemPackages = lib.optional (!kde) translations;
  environment.pathsToLink = [ "/share/locale" ];
  services.displayManager.sddm = {
    theme = "${jade}";
    extraPackages = lib.mkIf (!kde) (with pkgs.kdePackages; [
      breeze-icons kirigami libplasma plasma-workspace plasma5support qtsvg qtvirtualkeyboard
    ]);
  };
}
