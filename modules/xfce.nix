{ lib, pkgs, ... }:
let
  branding = import ../packages/branding.nix { inherit pkgs; };
  theme = import ../packages/xfce-theme.nix { inherit pkgs; };
  wallpaper = pkgs.writeShellApplication {
    name = "ayusos-xfce-wallpaper";
    runtimeInputs = [ pkgs.xfconf pkgs.coreutils pkgs.gnugrep pkgs.xrandr pkgs.gawk ];
    text = ''
      export AYUSOS_WALLPAPER="${branding}/share/wallpapers/org.ayusos.wallpaper.quietud-de-jade/contents/images_dark/3840x2160.png"
      ${builtins.readFile ../packages/xfce-wallpaper.sh}
    '';
  };
in {
  imports = [ ./common.nix ];
  services.blueman.enable = true;
  services.xserver = {
    enable = true;
    desktopManager.xfce.enable = true;
    displayManager.lightdm = {
      enable = true;
      background = ../assets/quietud-de-jade/oscuro.png;
      greeters.gtk = {
        enable = true;
        theme = { name = "AyusOS-Rolling"; package = theme; };
        iconTheme = { name = "AyusOS"; package = branding; };
        clock-format = "%A, %d de %B  ·  %H:%M";
        indicators = [ "~spacer" "~clock" "~spacer" "~session" "~language" "~a11y" "~power" ];
        extraConfig = ''
          default-user-image = ${../assets/quietud-de-jade/ayusos-logo.png}
          user-background = false
          font-name = Noto Sans 11
        '';
      };
    };
  };
  services.displayManager.defaultSession = lib.mkDefault "xfce";
  # Xfce already includes Mousepad, Parole, Ristretto and Thunar.
  environment.systemPackages = with pkgs; [
    atril xarchiver greybird xfce4-docklike-plugin simple-scan
    (import ../packages/bazaar-panel.nix { inherit pkgs; desktop = "xfce"; })
    (import ../packages/xfce-balance-spacer.nix { inherit pkgs; })
  ];
  programs.thunar.plugins = [
    # Thunar looks for the adapter under the plugin's own libexec directory.
    (pkgs.thunar-archive-plugin.overrideAttrs (old: {
      postInstall = (old.postInstall or "") + ''
        ln -s ${pkgs.xarchiver}/libexec/thunar-archive-plugin/xarchiver.tap \
          "$out/libexec/thunar-archive-plugin/xarchiver.tap"
      '';
    }))
  ];
  environment.pathsToLink = [ "/share/themes" ];
  # The upstream panel migration loads default.xml only when the user's
  # panel layout is absent. Docklike likewise reads this vendor rc only
  # until its per-user plugin preferences exist. No autostart rewrite.
  environment.etc."xdg/xfce4/panel/default.xml".source = ../config/xfce-panel.xml;
  environment.etc."xdg/xfce4/panel/docklike.rc".source = "${branding}/etc/xdg/xfce4/panel/docklike.rc";
  environment.etc."xdg/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml".text = ''
    <?xml version="1.0" encoding="UTF-8"?>
    <channel name="xsettings" version="1.0">
      <property name="Net" type="empty">
        <property name="ThemeName" type="string" value="AyusOS-Rolling"/>
        <property name="IconThemeName" type="string" value="AyusOS"/>
      </property>
      <property name="Gtk" type="empty">
        <property name="FontName" type="string" value="Noto Sans 11"/>
      </property>
    </channel>
  '';
  environment.etc."xdg/xfce4/xfconf/xfce-perchannel-xml/xfwm4.xml".text = ''
    <?xml version="1.0" encoding="UTF-8"?>
    <channel name="xfwm4" version="1.0">
      <property name="general" type="empty">
        <property name="theme" type="string" value="AyusOS-Rolling"/>
        <property name="title_font" type="string" value="Noto Sans Bold 10"/>
      </property>
    </channel>
  '';
  environment.etc."xdg/autostart/ayusos-xfce-wallpaper.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=AyusOS: fondo inicial
    Exec=${wallpaper}/bin/ayusos-xfce-wallpaper
    OnlyShowIn=XFCE;
    Terminal=false
  '';
}
