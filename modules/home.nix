{ pkgs, ... }: {
  home.packages = with pkgs; [
    firefox foot fuzzel waybar mako swaylock swayidle
    nautilus file-roller networkmanagerapplet pavucontrol blueman
    brightnessctl playerctl wl-clipboard libnotify wdisplays
    adwaita-icon-theme xwayland-satellite
  ];
  xdg.configFile = {
    "niri/config.kdl".source = ../config/niri.kdl;
    "waybar/config".source = ../config/waybar.json;
    "waybar/style.css".source = ../config/waybar.css;
    "fuzzel/fuzzel.ini".source = ../config/fuzzel.ini;
    "swaylock/config".source = ../config/swaylock;
  };
  gtk = {
    enable = true;
    font = { name = "Inter"; size = 11; };
    theme = { name = "Adwaita-dark"; package = pkgs.gnome-themes-extra; };
    iconTheme = { name = "Adwaita"; package = pkgs.adwaita-icon-theme; };
    gtk3.extraConfig.gtk-application-prefer-dark-theme = true;
    gtk4.extraConfig.gtk-application-prefer-dark-theme = true;
  };
  dconf.settings."org/gnome/desktop/interface".color-scheme = "prefer-dark";
  programs.foot = {
    enable = true;
    settings = {
      main.font = "monospace:size=11";
      colors = { background = "101820"; foreground = "e6edf3"; regular2 = "63d9bd"; };
    };
  };
  services.mako = {
    enable = true;
    settings = {
      font = "Inter 11";
      background-color = "#192630";
      text-color = "#e6edf3";
      border-color = "#63d9bd";
      border-size = 2;
      border-radius = 10;
      default-timeout = 7000;
    };
  };
  services.swayidle = {
    enable = true;
    timeouts = [
      { timeout = 300; command = "${pkgs.swaylock}/bin/swaylock -f"; }
      { timeout = 600; command = "${pkgs.niri}/bin/niri msg action power-off-monitors";
        resumeCommand = "${pkgs.niri}/bin/niri msg action power-on-monitors"; }
    ];
    events = [
      { event = "before-sleep"; command = "${pkgs.swaylock}/bin/swaylock -f"; }
      { event = "lock"; command = "${pkgs.swaylock}/bin/swaylock -f"; }
    ];
  };
  systemd.user.services.ayusos-polkit = {
    Unit = {
      Description = "Autenticación gráfica AyusOS";
      After = [ "graphical-session.target" ];
      PartOf = [ "graphical-session.target" ];
    };
    Service = {
      ExecStart = "${pkgs.polkit_gnome}/libexec/polkit-gnome-authentication-agent-1";
      Restart = "on-failure";
    };
    Install.WantedBy = [ "graphical-session.target" ];
  };
}
