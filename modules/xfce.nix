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
  };
  services.displayManager.sddm.enable = true;
  services.displayManager.defaultSession = lib.mkDefault "xfce";
  environment.systemPackages = with pkgs; [ mousepad theme greybird gnome-software ];
  environment.pathsToLink = [ "/share/themes" ];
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
