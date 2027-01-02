{ pkgs, desktop ? "kde" }:
assert builtins.elem desktop [ "kde" "xfce" ];
let
  launcher = pkgs.writeShellApplication {
    name = "ayusos-launch-bazaar";
    runtimeInputs = [ pkgs.flatpak ] ++ (if desktop == "xfce" then [ pkgs.zenity ] else [ pkgs.kdePackages.kdialog ]);
    text = ''
      export AYUSOS_BAZAAR_DIALOG=${if desktop == "xfce" then "zenity" else "kdialog"}
    '' + builtins.readFile ../scripts/launch-bazaar.sh;
  };
  desktopId = "io.github.kolunmi.Bazaar";
in pkgs.runCommand "ayusos-bazaar-panel-launcher" {} ''
  mkdir -p "$out/share/applications"
  # Same desktop ID as Flatpak's export, not a second application. The panel can
  # resolve the pin from first login; either desktop entry launches Bazaar.
  cat > "$out/share/applications/${desktopId}.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Bazaar
Name[es]=Bazar
GenericName=App Store
GenericName[es]=Tienda de aplicaciones
Comment=Add, remove or update Flatpak applications
Comment[es]=Instalar, eliminar o actualizar aplicaciones Flatpak
Exec=${launcher}/bin/ayusos-launch-bazaar %U
Icon=${desktopId}
Terminal=false
Categories=GTK;Utility;
Keywords=System;Package;Manager;Discover;Flatpak;Software;App;Store;
StartupNotify=true
MimeType=x-scheme-handler/appstream;x-scheme-handler/flatpak;x-scheme-handler/flatpak+https;application/vnd.flatpak;application/vnd.flatpak.ref;application/metainfo+xml;
Actions=new-window;
X-Flatpak=${desktopId}

[Desktop Action new-window]
Name=New Window
Name[es]=Nueva ventana
Exec=${launcher}/bin/ayusos-launch-bazaar %U
DESKTOP
  install -Dm644 ${../assets/bazaar-panel/io.github.kolunmi.Bazaar.svg} \
    "$out/share/icons/hicolor/scalable/apps/${desktopId}.svg"
  install -Dm644 ${../assets/bazaar-panel/README.md} \
    "$out/share/doc/ayusos-bazaar-panel/ICON-LICENSE.md"
''
