{ pkgs, ... }:
let
  art = import ../packages/boot-art.nix { inherit pkgs; };
in {
  isoImage.appendToMenuLabel = "  -  Iniciar AyusOS";
  isoImage.grubTheme = "${art}/grub";
  isoImage.splashImage = "${art}/bios.png";
  isoImage.syslinuxTheme = ''
    MENU TITLE AyusOS  |  Instalacion y recuperacion
    MENU RESOLUTION 800 600
    MENU ROWS 7
    MENU MARGIN 11
    MENU COLOR SCREEN 37;40 #FFFFFFFF #00000000 none
    MENU COLOR BORDER 30;44 #00000000 #00000000 none
    MENU COLOR TITLE 1;36;44 #FF59E3BD #00000000 none
    MENU COLOR UNSEL 37;44 #FFFFFFFF #00000000 none
    MENU COLOR SEL 7;37;40 #FFFFFFFF #FF11715F none
  '';
}
