{ pkgs }:
pkgs.runCommand "ayusos-boot-jade" { nativeBuildInputs = [ pkgs.imagemagick ]; } ''
    mkdir -p "$out/grub"
    magick ${../assets/quietud-de-jade/oscuro.png} -resize 1600x900 -strip PNG24:"$out/grub/jade.png"
    magick ${../assets/quietud-de-jade/oscuro.png} -resize '800x600!' -strip PNG8:"$out/bios.png"
    fonts=${pkgs.dejavu_fonts}/share/fonts/truetype
    ${pkgs.grub2_efi}/bin/grub-mkfont -s 30 -r 0x20-0xff -o "$out/grub/title.pf2" "$fonts/DejaVuSans-Bold.ttf"
    ${pkgs.grub2_efi}/bin/grub-mkfont -s 20 -r 0x20-0xff -o "$out/grub/menu.pf2" "$fonts/DejaVuSans.ttf"
    cp ${../iso/grub-theme.txt} "$out/grub/theme.txt"
    cp ${pkgs.grub2_efi}/share/grub/unicode.pf2 "$out/grub/"
    cp -r "$out/grub" "$out/installed"
    chmod u+w "$out/installed/theme.txt"
    substituteInPlace "$out/installed/theme.txt" \
      --replace-fail 'Instalación y recuperación' 'Inicio y recuperación'
  ''
