{ pkgs, desktop }:
let kde = desktop == "kde"; in pkgs.testers.runNixOSTest {
  name = "ayusos-avatar-${desktop}";
  node.pkgsReadOnly = false;
  enableOCR = true;
  nodes.machine = { ... }: {
    imports = [ (../modules + "/${desktop}.nix") ];
    system.stateVersion = "26.11";
    users.users.rc3test = { isNormalUser = true; uid = 1000; initialPassword = "rc3-lab-only"; };
    services.displayManager.autoLogin = { enable = true; user = "rc3test"; };
    systemd.services.ayusos-flathub.enable = false;
    systemd.timers.ayusos-bazaar.enable = false;
    systemd.timers.ayusos-default-flatpaks.enable = false;
    systemd.timers.ayusos-flatpak-system.enable = false;
    systemd.user.timers.ayusos-flatpak-user.enable = false;
    virtualisation.memorySize = 4096;
    virtualisation.cores = 2;
    virtualisation.graphics = true;
    environment.systemPackages = [ pkgs.python3 ];
  };
  testScript = ''
    import datetime, shlex
    machine.start()
    machine.wait_until_succeeds("pgrep -u rc3test ${if kde then "plasmashell" else "xfce4-panel"}")
    service = "org.freedesktop.Accounts"
    path = "/org/freedesktop/Accounts/User1000"
    prop = f"busctl --json=short get-property {service} {path} {service}.User IconFile | python3 -c 'import json,sys; d=json.load(sys.stdin)[\"data\"]; print(d[0] if isinstance(d,list) else d)'"
    gallery = "/run/current-system/sw/share/plasma/avatars/"
    rolling = gallery + "AyusOS Rolling.png"
    hacker = gallery + "AyusOS Hacker.png"
    machine.wait_until_succeeds("test -f /home/rc3test/.local/state/ayusos/avatar-initial-v1", timeout=datetime.timedelta(seconds=60))
    machine.succeed(f"cmp \"$({prop})\" {shlex.quote(rolling)}")
    machine.succeed(f"cmp /etc/skel/.face {shlex.quote(rolling)}")
    machine.succeed("useradd -m -u 1100 rc3added; cmp /home/rc3added/.face /etc/skel/.face")
    machine.succeed("test $(find -L " + gallery + " -maxdepth 1 -name 'AyusOS *.png' | wc -l) = 3")
    machine.succeed("echo '2f761bfd2d141725d160c658a0d2d2f8d6e0ca1bd3afa0b8f26fd7d629366fb3  " + hacker + "' | sha256sum -c")
    print("REAL_DEFAULT_NEW_ACCOUNT_AND_GALLERY_PASS")
    if ${if kde then "True" else "False"}:
        machine.succeed("runuser -u rc3test -- env XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus WAYLAND_DISPLAY=wayland-0 systemd-run --user --collect --unit avatar-kcm kcmshell6 kcm_users")
        machine.wait_until_succeeds("pgrep -u rc3test kcmshell6")
        machine.screenshot("native-user-settings")
    # Call the same actual AccountsService backend as the native chooser using
    # the logged-in user; verify the selected custom avatar persists on re-run.
    machine.succeed(f"runuser -u rc3test -- busctl call {service} {path} {service}.User SetIconFile s {shlex.quote(hacker)}")
    machine.succeed(f"cmp \"$({prop})\" {shlex.quote(hacker)}")
    machine.succeed("runuser -u rc3test -- env HOME=/home/rc3test ayusos-register-avatar")
    machine.succeed(f"cmp \"$({prop})\" {shlex.quote(hacker)}")
    print("REAL_CUSTOM_AVATAR_PRESERVED_PASS")
  '';
}
