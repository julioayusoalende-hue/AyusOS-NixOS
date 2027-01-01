# Integrate only into installed stable maintenance profile. Do not import the
# legacy update-notifications module in the same profile.
{ stableUpdate }:
{ config, lib, pkgs, ... }:
let
  python = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
  client = pkgs.runCommand "ayusos-stable-gui-source" {} ''
    mkdir -p "$out"
    cp ${../scripts/update_notifications.py} "$out/update_notifications.py"
    cp ${../scripts/backup_notice.py} "$out/backup_notice.py"
    substitute ${../scripts/stable_gui.py} "$out/stable_gui.py" \
      --replace-fail '@STABLE_ROOT_COMMAND@' '${stableUpdate}/bin/ayusos-stable-update' \
      --replace-fail '@SYSTEMCTL@' '${pkgs.systemd}/bin/systemctl' \
      --replace-fail '@ZENITY@' '${pkgs.zenity}/bin/zenity'
  '';
  notifier = pkgs.writeShellApplication {
    name = "ayusos-stable-update-gui";
    runtimeInputs = [ pkgs.systemd pkgs.zenity ];
    text = ''
      export GI_TYPELIB_PATH="${lib.makeSearchPath "lib/girepository-1.0" [ pkgs.glib.out pkgs.gobject-introspection ]}"''${GI_TYPELIB_PATH:+:$GI_TYPELIB_PATH}
      exec ${python}/bin/python3 -I -B -c 'import sys,runpy;sys.path.insert(0,"'"${client}"'");runpy.run_module("stable_gui",run_name="__main__")' "$@"
    '';
  };
  status = pkgs.makeDesktopItem {
    name = "ayusos-stable-update-status";
    desktopName = "AyusOS · Actualizaciones";
    genericName = "Actualizaciones y reinicio";
    exec = "${notifier}/bin/ayusos-stable-update-gui --status";
    icon = "system-software-update";
    terminal = false;
    categories = [ "System" ];
    onlyShowIn = [ "KDE" "XFCE" ];
  };
in {
  config = lib.mkIf config.ayusos.maintenance.enable {
    environment.systemPackages = [ notifier status ];
    environment.etc."xdg/autostart/ayusos-stable-update-notifications.desktop".text = ''
      [Desktop Entry]
      Type=Application
      Name=AyusOS · Actualizaciones
      Exec=${notifier}/bin/ayusos-stable-update-gui --watch
      Icon=system-software-update
      Terminal=false
      OnlyShowIn=KDE;XFCE;
      NoDisplay=true
    '';
    # No broad privileged permission. This fixed root service performs
    # authenticated check-only; apply/confirm always require normal pkexec.
    security.polkit.extraConfig = ''
      polkit.addRule(function(action, subject) {
        if (action.id == "org.freedesktop.systemd1.manage-units"
            && action.lookup("unit") == "ayusos-stable-check.service"
            && action.lookup("verb") == "start" && subject.local && subject.active) {
          return polkit.Result.YES;
        }
      });
    '';
  };
}
