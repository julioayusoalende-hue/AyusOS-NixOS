{ pkgs }:
let
  backend = pkgs.writeShellApplication {
    name = "ayusos-factory-backend";
    runtimeInputs = with pkgs; [ python3 btrfs-progs util-linux nixos-enter systemd coreutils ];
    text = ''exec python3 ${../scripts/factory_reset.py} "$@"'';
  };
  gui = pkgs.writeShellApplication {
    name = "ayusos-factory-reset";
    runtimeInputs = with pkgs; [ zenity util-linux backend gnugrep ];
    text = builtins.readFile ../scripts/factory-reset-gui.sh;
  };
  desktop = pkgs.makeDesktopItem {
    name = "ayusos-factory-reset";
    desktopName = "Restablecimiento de fábrica";
    genericName = "Recuperación de AyusOS";
    exec = "${gui}/bin/ayusos-factory-reset";
    icon = "system-reboot";
    categories = [ "System" "Settings" ];
  };
in { inherit backend gui desktop; }
