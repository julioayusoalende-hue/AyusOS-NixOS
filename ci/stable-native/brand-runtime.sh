#!/bin/bash
# Actual native desktop settings + original artwork bytes, disposable guest.
set -euo pipefail
de="$1" phase="$2"
case "$de" in kde|xfce);; *) exit 2;; esac
test "$(id -u)" = 0
case "$(systemd-detect-virt)" in kvm|qemu);; *) exit 1;; esac
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$de-main")" = /dev/vda
test "$(readlink -f "/dev/disk/by-id/virtio-ayusos-rc3-$de-bak")" = /dev/vdb
test ! -e /etc/ayusos/live
uid=$(id -u rc3test); home=/home/rc3test
as_user(){ runuser -u rc3test -- env HOME="$home" XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" "$@"; }
pair=/run/current-system/sw/share/wallpapers/org.ayusos.wallpaper.quietud-de-jade/contents
for map in claro:images oscuro:images_dark; do
 variant="${map%:*}"; directory="${map#*:}"
 cmp "$pair/$directory/3840x2160.png" "/etc/nixos/ayusos/assets/quietud-de-jade/$variant.png"
done
test -s /run/current-system/sw/share/wallpapers/org.ayusos.wallpaper.quietud-de-jade/metadata.json
if [ "$phase" = defaults ]; then
 if [ "$de" = kde ]; then
   test "$(as_user kreadconfig6 --file kdeglobals --group General --key ColorScheme)" = AyusOSRolling
   test "$(as_user kreadconfig6 --file kdeglobals --group Icons --key Theme)" = AyusOS
   test "$(as_user kreadconfig6 --file kdeglobals --group KDE --key LookAndFeelPackage)" = org.ayusos.rolling.desktop
   as_user busctl --user call org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell evaluateScript s 'var d=desktops();if(!d.length)throw Error("no desktop");for(var i=0;i<d.length;i++){d[i].currentConfigGroup=["Wallpaper","org.kde.image","General"];var v=d[i].readConfig("Image");if(!String(v).includes("org.ayusos.wallpaper.quietud-de-jade"))throw Error(String(v));print(v);}' | grep -F org.ayusos.wallpaper.quietud-de-jade
 else
   test "$(as_user xfconf-query -c xsettings -p /Net/ThemeName)" = AyusOS-Rolling
   test "$(as_user xfconf-query -c xsettings -p /Net/IconThemeName)" = AyusOS
   test "$(as_user xfconf-query -c xfwm4 -p /general/theme)" = AyusOS-Rolling
   mapfile -t props < <(as_user xfconf-query -c xfce4-desktop -l | grep '/last-image$')
   test "${#props[@]}" -gt 0
   for prop in "${props[@]}"; do
     image=$(as_user xfconf-query -c xfce4-desktop -p "$prop")
     case "$image" in */org.ayusos.wallpaper.quietud-de-jade/contents/images_dark/3840x2160.png) cmp "$image" "$pair/images_dark/3840x2160.png";; *) exit 1;; esac
   done
 fi
 echo NATIVE_BRANDING_DEFAULT_ACTIVE_ORIGINAL_PAIR_THEME_PASS
elif [ "$phase" = customize ]; then
 # Copy exact alternative artwork from original distro assets only into
 # disposable lab user's home. Use the genuine desktop runtime controls.
 custom="$home/ayusos-lab-custom-wallpaper.jpg"
 test ! -e "$custom"
 install -m 0644 -o rc3test -g users /etc/nixos/ayusos/assets/rolling/cumbre-de-jade/claro.jpg "$custom"
 if [ "$de" = kde ]; then
   as_user busctl --user call org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell evaluateScript s 'var d=desktops();if(!d.length)throw Error("no desktops");for(var i=0;i<d.length;i++){d[i].currentConfigGroup=["Wallpaper","org.kde.image","General"];d[i].writeConfig("Image","file:///home/rc3test/ayusos-lab-custom-wallpaper.jpg");print(d[i].readConfig("Image"));}' | grep -F "$custom"
 else
   mapfile -t props < <(as_user xfconf-query -c xfce4-desktop -l | grep '/last-image$'); test "${#props[@]}" -gt 0
   for prop in "${props[@]}"; do as_user xfconf-query -c xfce4-desktop -p "$prop" -s "$custom"; done
 fi
 echo NATIVE_CUSTOM_WALLPAPER_SET
elif [ "$phase" = preserve ]; then
 custom="$home/ayusos-lab-custom-wallpaper.jpg"
 cmp "$custom" /etc/nixos/ayusos/assets/rolling/cumbre-de-jade/claro.jpg
 if [ "$de" = kde ]; then
   as_user busctl --user call org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell evaluateScript s 'var d=desktops();if(!d.length)throw Error("no desktop");for(var i=0;i<d.length;i++){d[i].currentConfigGroup=["Wallpaper","org.kde.image","General"];var v=d[i].readConfig("Image");if(!String(v).includes("ayusos-lab-custom-wallpaper.jpg"))throw Error(String(v));print(v);}' | grep -F "$custom"
 else
   mapfile -t props < <(as_user xfconf-query -c xfce4-desktop -l | grep '/last-image$'); test "${#props[@]}" -gt 0
   for prop in "${props[@]}"; do test "$(as_user xfconf-query -c xfce4-desktop -p "$prop")" = "$custom"; done
 fi
 echo NATIVE_CUSTOM_WALLPAPER_SURVIVED_ACTUAL_BOOT
else exit 2
fi
