# Synthetic disposable test fixture ONLY. Never ship this file or image.
{ config, lib, pkgs, ... }:
let
  py = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
  probe = pkgs.writeShellApplication {
    name = "rc4-lab-notification-probe";
    runtimeInputs = [ py ];
    text = ''
      export GI_TYPELIB_PATH="${lib.makeSearchPath "lib/girepository-1.0" [ pkgs.at-spi2-core pkgs.glib.out pkgs.gobject-introspection ]}"
      exec ${py}/bin/python3 /mnt/guest/notification_probe.py "$@"
    '';
  };
  desktopProbe = pkgs.writeShellApplication {
    name = "rc4-lab-desktop-dispatch";
    runtimeInputs = [ pkgs.systemd pkgs.coreutils ];
    text = ''
      test "$(id -un)" = rc4lab
      test -n "''${XDG_SESSION_ID:-}"
      test "$(loginctl show-session "$XDG_SESSION_ID" -p Active --value)" = yes
      test "$(loginctl show-session "$XDG_SESSION_ID" -p Remote --value)" = no
      d="''${XDG_RUNTIME_DIR:?}/rc4-lab-desktop"
      umask 077
      test ! -L "$d"
      mkdir -p -- "$d"
      test "$(stat -c '%u:%a' -- "$d")" = "$(id -u):700"
      printf '%s\n' "$XDG_SESSION_ID" > "$d/ready"
      while sleep 1; do
        if test -f "$d/request"; then
          IFS= read -r op < "$d/request"
          rm "$d/request"
          case "$op" in
            check) rc=0; systemctl start ayusos-rc4-testing-check.service || rc=$?; printf '%s\n' "$rc" > "$d/response" ;;
            gui) rc=0; /run/current-system/sw/bin/ayusos-rc4-testing-update || rc=$?; printf '%s\n' "$rc" > "$d/response" ;;
            *) exit 88 ;;
          esac
        fi
      done
    '';
  };
in {
  environment.etc."xdg/autostart/rc4-lab-desktop-dispatch.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=RC4 disposable desktop test control
    Exec=${desktopProbe}/bin/rc4-lab-desktop-dispatch
    X-GNOME-Autostart-enabled=true
    OnlyShowIn=XFCE;
  '';
  environment.systemPackages = [ pkgs.python3 pkgs.openssl probe pkgs.xprop ];

  services.displayManager.autoLogin = { enable = true; user = "rc4lab"; };
  # Disable unrelated periodic tasks only; actual update timer remains unmodified.
  systemd.services.ayusos-flathub.enable = false;
  systemd.timers.ayusos-bazaar.enable = false;
  systemd.timers.ayusos-default-flatpaks.enable = false;
  systemd.timers.ayusos-flatpak-system.enable = false;
  systemd.user.timers.ayusos-flatpak-user.enable = false;
  systemd.timers.ayusos-cleanup.enable = false;
  # Test control through private QEMU ISA serial, no SSH or listener.
  systemd.services.rc4-lab-control = {
    description = "Disposable RC4 serial control (LAB ONLY)";
    wantedBy = [ "multi-user.target" ];
    after = [ "local-fs.target" ];
    path = [ pkgs.bash pkgs.coreutils pkgs.util-linux pkgs.gnugrep pkgs.systemd ];
    serviceConfig = { Type = "simple"; Restart = "no"; };
    script = ''
      set -euo pipefail
      test "$(id -u)" = 0
      case "$(systemd-detect-virt)" in kvm|qemu) ;; *) exit 88;; esac
      serial() { cat "/sys/class/block/$1/serial" 2>/dev/null || cat "/sys/class/block/$1/device/serial"; }
      test "$(serial vda):$(serial vdb)" = "ayusos-rc3-xfce-main:ayusos-rc3-xfce-bak"
      test -c /dev/ttyS0 && test -c /dev/ttyS1
      mkdir -p /mnt/guest
      timeout 60 mount -o ro -L RC3LAB /mnt/guest
      findmnt -no OPTIONS /mnt/guest | grep -qw ro
      export PATH=/run/current-system/sw/bin:/run/wrappers/bin:/run/current-system/sw/sbin:$PATH
      exec bash /mnt/guest/qa-agent.sh
    '';
  };
}
