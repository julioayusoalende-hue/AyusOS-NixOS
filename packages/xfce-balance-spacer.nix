{ pkgs }:
pkgs.stdenv.mkDerivation {
  pname = "ayusos-xfce-balance-spacer";
  version = "1.0.0";
  src = ./xfce-balance-spacer;
  strictDeps = true;
  nativeBuildInputs = [ pkgs.pkg-config ];
  buildInputs = [ pkgs.xfce4-panel pkgs.xfconf pkgs.gtk3 ];
  dontConfigure = true;
  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -O2 -Wall -Wextra -Werror -fPIC -shared \
      $(pkg-config --cflags libxfce4panel-2.0 libxfconf-0) \
      spacer.c -o libayusos-balance-spacer.so \
      $(pkg-config --libs libxfce4panel-2.0 libxfconf-0) -Wl,-z,defs
    runHook postBuild
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 libayusos-balance-spacer.so "$out/lib/xfce4/panel/plugins/libayusos-balance-spacer.so"
    install -Dm644 ayusos-balance-spacer.desktop "$out/share/xfce4/panel/plugins/ayusos-balance-spacer.desktop"
    runHook postInstall
  '';
  meta = {
    description = "Transparent fixed panel balance spacer for AyusOS Xfce";
    license = pkgs.lib.licenses.gpl3Plus;
    platforms = pkgs.lib.platforms.linux;
  };
}
