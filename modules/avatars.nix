{ pkgs, ... }:
let
  gallery = pkgs.runCommand "ayusos-user-avatars" {} ''
    mkdir -p "$out/share/plasma/avatars/ayusos"
    cp ${../assets/avatars}/*.png "$out/share/plasma/avatars/ayusos/"
    mkdir -p "$out/share/ayusos/avatars"
    ln -s "$out/share/plasma/avatars/ayusos/AyusOS Rolling.png" "$out/share/ayusos/avatars/default.png"
  '';
  register = pkgs.writeShellApplication {
    name = "ayusos-register-avatar";
    runtimeInputs = [ pkgs.python3 pkgs.systemd ];
    text = ''
      exec python3 ${../packages/register-avatar.py} "${gallery}/share/ayusos/avatars/default.png"
    '';
  };
in {
  services.accounts-daemon.enable = true;
  environment.systemPackages = [ gallery register ];
  environment.pathsToLink = [ "/share/plasma" "/share/ayusos/avatars" ];
  # AccountsService/useradd-created homes use the standard skeleton. NixOS
  # declaratively created homes do not copy it, so login registration also
  # supports an absent .face. Never copy into existing homes as root.
  environment.etc."skel/.face" = {
    source = "${gallery}/share/plasma/avatars/ayusos/AyusOS Rolling.png";
    mode = "0644";
  };
  environment.etc."xdg/autostart/ayusos-avatar.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=AyusOS: avatar inicial
    Exec=${register}/bin/ayusos-register-avatar
    OnlyShowIn=KDE;XFCE;
    Terminal=false
    NoDisplay=true
  '';
}
