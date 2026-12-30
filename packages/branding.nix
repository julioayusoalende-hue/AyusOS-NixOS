{ pkgs }:
pkgs.runCommand "ayusos-rolling-branding" { nativeBuildInputs = [ pkgs.python3 ]; } ''
  mkdir -p $out/share/{color-schemes,plasma,icons,wallpapers,ayusos} $out/etc/xdg
  cp ${../assets/rolling/AyusOSRolling.colors} $out/share/color-schemes/AyusOSRolling.colors
  cp -r ${../assets/rolling/look-and-feel} $out/share/plasma/look-and-feel
  cp -r ${../assets/rolling/icons/AyusOS} $out/share/icons/AyusOS
  chmod -R u+w $out
  install -Dm644 ${../assets/quietud-de-jade/ayusos-logo.png} "$out/share/icons/hicolor/256x256/apps/ayusos.png"
  cp ${../assets/rolling/kdeglobals} $out/etc/xdg/kdeglobals
  cp ${../assets/rolling/breezerc} $out/etc/xdg/breezerc
  substituteInPlace $out/etc/xdg/kdeglobals \
    --replace-fail 'TerminalApplication=ghostty' 'TerminalApplication=konsole' \
    --replace-fail 'TerminalService=com.mitchellh.ghostty.desktop' 'TerminalService=org.kde.konsole.desktop'
  # Desktop file names in LibreOffice's Nix package can differ from distro
  # packages. Resolve only the Start Center, not Writer or another component.
  officeDesktop=
  for candidate in startcenter.desktop libreoffice-startcenter.desktop; do
    if [ -f ${pkgs.libreoffice}/share/applications/"$candidate" ]; then
      officeDesktop="$candidate"
      break
    fi
  done
  test -n "$officeDesktop"
  cat > $out/share/ayusos/plasma-panel.ini <<INI
[Panel]
Launchers=applications:org.kde.dolphin.desktop,applications:org.kde.konsole.desktop,applications:chromium-browser.desktop,applications:thunderbird.desktop,applications:$officeDesktop,applications:io.github.kolunmi.Bazaar.desktop,applications:systemsettings.desktop
ClockDateDisplayFormat=BelowTime
INI
  grep -Fq applications:chromium-browser.desktop $out/share/ayusos/plasma-panel.ini
  # Xfce Docklike resolves the same LibreOffice desktop file by ID without
  # its suffix. Generate a vendor default, not a per-user configuration.
  mkdir -p "$out/etc/xdg/xfce4/panel"
  substitute ${../config/xfce-docklike.rc} "$out/etc/xdg/xfce4/panel/docklike.rc" \
    --replace-fail '@office@' "''${officeDesktop%.desktop}"
  layout=$out/share/plasma/look-and-feel/org.ayusos.rolling.desktop/contents/layouts/org.kde.plasma.desktop-layout.js
  # The Rolling import remains immutable and hash-checked. Apply the NixOS
  # variant in the output derivation instead of editing imported artwork.
  install -m644 ${./plasma-panel.js} "$layout"
  substituteInPlace "$layout" \
    --replace-fail '/usr/local/share/wallpapers/Next' "$out/share/wallpapers/org.ayusos.wallpaper.quietud-de-jade/" \
    --replace-fail '/usr/share/ayusos/plasma-panel.ini' "$out/share/ayusos/plasma-panel.ini"
  # Cursor de Breeze disponible en NixOS; no se presupone Capitaine.
  substituteInPlace $out/share/plasma/look-and-feel/org.ayusos.rolling.desktop/contents/defaults \
    --replace-fail 'Image=Next' 'Image=org.ayusos.wallpaper.quietud-de-jade' \
    --replace-fail 'cursorTheme=capitaine' 'cursorTheme=breeze_cursors'
  python3 ${./wallpapers.py} ${../assets/rolling} "$out/share/wallpapers" ${../assets/quietud-de-jade}
  for variant in images images_dark; do
    test -s "$out/share/wallpapers/org.ayusos.wallpaper.quietud-de-jade/contents/$variant/3840x2160.png"
  done
  papirus=${pkgs.papirus-icon-theme}/share/icons/Papirus
  # Xfce resolves the default Applications button through the current icon theme.
  apps=$out/share/icons/AyusOS/128x128/apps
  ln -s ayusos-inicio.png "$apps/org.xfce.panel.applicationsmenu.png"
  test -s "$apps/org.xfce.panel.applicationsmenu.png"
  ln -s "$papirus/64x64/places/user-teal-desktop.svg" "$apps/org.xfce.panel.showdesktop.svg"
  for app in org.kde.dolphin dolphin org.xfce.thunar thunar system-file-manager; do
    ln -s "$papirus/64x64/places/folder-teal.svg" "$out/share/icons/AyusOS/128x128/apps/$app.svg"
  done
  for size in 16 22 24 32 48 64; do
    places=$out/share/icons/AyusOS/''${size}x''${size}/places
    mkdir -p "$places"
    for icon in "$papirus/''${size}x''${size}/places/"*.svg; do
      [ -L "$icon" ] || continue
      # KDE tries dash-shortened status icon names in the active theme
      # before inherited themes. Keep network folders out of that fallback.
      case "$(basename "$icon")" in
        network.svg|network-*.svg) continue ;;
      esac
      # Papirus aliases can span several links, e.g. publicshare -> image-people.
      original=$(readlink -f "$icon")
      original=''${original##*/}
      case "$original" in
        folder-blue.svg|folder-blue-*.svg|user-blue-*.svg)
          teal="$papirus/''${size}x''${size}/places/''${original/-blue/-teal}"
          [ ! -f "$teal" ] || ln -sf "$teal" "$places/$(basename "$icon")" ;;
      esac
    done
    for alias in "$places"/network.svg "$places"/network-*.svg; do
      test ! -e "$alias" && test ! -L "$alias"
    done
    # Papirus uses monochrome icons at 16px.
    if [ "$size" != 16 ]; then
      test "$places/folder-network.svg" -ef "$papirus/''${size}x''${size}/places/folder-teal-network.svg"
      for alias in folder-public folder-publicshare folder-image-people; do
        test "$places/$alias.svg" -ef "$papirus/''${size}x''${size}/places/folder-teal-image-people.svg"
      done
    fi
  done
''
