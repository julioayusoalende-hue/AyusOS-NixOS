{ pkgs }:
let
  python = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
  helper = pkgs.writeShellScript "ayusos-store-native" ''
    export PATH=${pkgs.lib.makeBinPath [ pkgs.nix pkgs.nixos-rebuild pkgs.coreutils ]}:/run/current-system/sw/bin
    exec ${pkgs.python3}/bin/python3 -I ${./.}/native.py "$@"
  '';
in pkgs.stdenvNoCC.mkDerivation {
  pname = "ayusos-store";
  version = "0.1";
  src = ./.;
  nativeBuildInputs = [ pkgs.wrapGAppsHook3 pkgs.gobject-introspection ];
  buildInputs = [ pkgs.gtk3 ];
  installPhase = ''
    mkdir -p $out/bin $out/share/applications
    makeWrapper ${python}/bin/python3 $out/bin/ayusos-store \
      --add-flags "${./.}/gui.py" --set AYUSOS_NATIVE ${helper} \
      --prefix PATH : ${pkgs.flatpak}/bin
    cat > $out/share/applications/ayusos-store.desktop <<EOF
    [Desktop Entry]
    Type=Application
    Name=Tienda de AyusOS (experimental)
    Exec=$out/bin/ayusos-store
    Icon=system-software-install
    Categories=System;PackageManager;
    EOF
  '';
}
