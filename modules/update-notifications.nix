{ config, lib, pkgs, ... }:
let
  python = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
  client = pkgs.runCommand "ayusos-notification-client-source" {} ''
    mkdir -p "$out"
    cp ${../scripts/update_notifications.py} "$out/update_notifications.py"
    cp ${../scripts/backup_notice.py} "$out/backup_notice.py"
  '';
  notifier = pkgs.writeShellApplication {
    name = "ayusos-update-notifications";
    runtimeInputs = [ pkgs.systemd pkgs.zenity ];
    text = ''
      export GI_TYPELIB_PATH="${lib.makeSearchPath "lib/girepository-1.0" [ pkgs.glib.out pkgs.gobject-introspection ]}''${GI_TYPELIB_PATH:+:$GI_TYPELIB_PATH}"
      exec ${python}/bin/python3 ${client}/update_notifications.py "$@"
    '';
  };
  status = pkgs.makeDesktopItem {
    name = "ayusos-update-status";
    desktopName = "AyusOS · Actualizaciones";
    genericName = "Estado de las actualizaciones y reinicio";
    comment = "Consultar el estado de las actualizaciones de AyusOS y reiniciar si procede";
    exec = "${notifier}/bin/ayusos-update-notifications --status";
    icon = "system-software-update";
    terminal = false;
    categories = [ "System" ];
    onlyShowIn = [ "KDE" "XFCE" ];
  };
in {
  # This is explicitly a desktop-user task, not a root service. The
  # maintenance module is not imported by the Live profiles.
  config = lib.mkIf config.ayusos.maintenance.enable {
    environment.systemPackages = [ notifier status ];
    environment.etc."xdg/autostart/ayusos-update-notifications.desktop".text = ''
      [Desktop Entry]
      Type=Application
      Name=AyusOS · Actualizaciones
      Exec=${notifier}/bin/ayusos-update-notifications --watch
      Icon=system-software-update
      Terminal=false
      OnlyShowIn=KDE;XFCE;
      NoDisplay=true
    '';
  };
}
