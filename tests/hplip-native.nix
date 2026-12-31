{ pkgs, desktop }:
assert builtins.elem desktop [ "kde" "xfce" ];
let
  kde = desktop == "kde";
  hp = pkgs.hplip.override { withPlugin = false; withQt5 = true; };
in pkgs.testers.runNixOSTest {
  name = "ayusos-rc3-hplip-native-${desktop}";
  enableOCR = true;
  node.pkgsReadOnly = false;
  nodes.client = { ... }: {
    imports = [ (../modules + "/${desktop}.nix") ../modules/maintenance.nix ];
    system.stateVersion = "26.11";
    users.users.rc3test = { isNormalUser = true; uid = 1000; initialPassword = "rc3-lab-only"; };
    services.displayManager.autoLogin = { enable = true; user = "rc3test"; };
    ayusos.maintenance.enable = true;
    # Test-only: no public updates or Flatpak network operations.
    systemd.services.ayusos-flathub.enable = false;
    systemd.timers.ayusos-bazaar.enable = false;
    systemd.timers.ayusos-default-flatpaks.enable = false;
    systemd.timers.ayusos-flatpak-system.enable = false;
    systemd.user.timers.ayusos-flatpak-user.enable = false;
    systemd.timers.ayusos-update.enable = false;
    systemd.timers.ayusos-cleanup.enable = false;
    virtualisation.memorySize = 4096;
    virtualisation.cores = 2;
    virtualisation.graphics = true;
    environment.systemPackages = [ pkgs.cups pkgs.sane-backends pkgs.glib pkgs.python3 pkgs.desktop-file-utils ];
  };
  testScript = ''
    import datetime
    import shlex
    import time

    def as_user(command):
        env = "XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "
        env += "${if kde then "WAYLAND_DISPLAY=wayland-0" else "DISPLAY=:0 XAUTHORITY=/home/rc3test/.Xauthority"}"
        return "runuser -u rc3test -- env " + env + " bash -c " + shlex.quote(command)

    client.start()
    failures = []
    try:
        with subtest("Native desktop and local print/scan security"):
            if ${if kde then "True" else "False"}:
                client.wait_until_succeeds("pgrep -u rc3test plasmashell")
            else:
                client.wait_for_x()
                client.wait_until_succeeds("pgrep -u rc3test xfce4-panel")
            client.wait_until_succeeds("test -S /run/user/1000/bus")
            # NixOS CUPS starts on demand from cups.socket. Trigger the real
            # scheduler as an unprivileged user, then assert service/listeners.
            client.wait_for_unit("cups.socket")
            client.wait_until_succeeds(as_user("lpstat -r"), timeout=datetime.timedelta(seconds=45))
            client.wait_for_unit("cups.service")
            sockets = client.succeed("ss -H -ltn | awk '$4 ~ /:631$/ {print $4}'").split()
            assert sockets and all(a in ("127.0.0.1:631", "[::1]:631") for a in sockets), sockets
            assert not client.succeed("ss -H -ltn | awk '$4 ~ /:6566$/ {print $4}'").strip()
            client.succeed("test -n \"$(find ${hp}/lib/sane -name 'libsane-hpaio.so*' -print -quit)\"")
            client.succeed("test -x ${hp}/lib/cups/backend/hp")
            client.succeed("test ! -e ${hp}/share/hplip/plugin.spec; test -z \"$(find ${hp}/share/hplip -path '*/plugins/*' -name '*.so' -print -quit)\"")
            # A synthetic SANE device; test backend only in its private directory.
            client.succeed(as_user("mkdir -p ~/sane-test; printf 'test\\n' > ~/sane-test/dll.conf; cp ${pkgs.sane-backends}/etc/sane.d/test.conf ~/sane-test/; SANE_CONFIG_DIR=$HOME/sane-test scanimage -L | tee ~/sane-devices; grep -F 'test:0' ~/sane-devices; SANE_CONFIG_DIR=$HOME/sane-test scanimage -d test:0 --format=pnm > ~/sane-test.pnm; test $(stat -c %s ~/sane-test.pnm) -gt 100"))
            print("HP_OPEN_DRIVER_LOCAL_CUPS_SYNTHETIC_SANE_PASS", sockets)
    except Exception as exc:
        print("HP_LOCAL_BACKEND_FAIL", str(exc))
        failures.append("local CUPS/SANE or session check")

    with subtest("Actual HP Device Manager desktop entry as logged-in user"):
        entries = client.succeed("grep -l '^Exec=.*hp-toolbox' /run/current-system/sw/share/applications/*.desktop").strip().splitlines()
        assert len(entries) == 1, entries
        entry = entries[0]
        real = client.succeed("readlink -f " + shlex.quote(entry)).strip()
        assert real.startswith("${hp}/share/applications/"), real
        print("HP_ACTUAL_DESKTOP_ENTRY", client.succeed("grep -E '^(Name|Exec|Terminal)=' " + shlex.quote(entry)))
        # GIO uses the same freedesktop .desktop entry and real session bus as
        # the desktop menu. Do not construct a different hp-toolbox command.
        # Use the actual graphical session environment, including XWayland
        # DISPLAY and XAUTHORITY exported by Plasma, not a guessed :0.0.
        # Wait until the graphical shell has finished session setup.
        if ${if kde then "True" else "False"}:
            client.wait_until_succeeds(as_user("systemctl --user show-environment | grep '^DISPLAY='"), timeout=datetime.timedelta(seconds=90))
            client.wait_until_succeeds(as_user("systemctl --user is-active graphical-session.target"), timeout=datetime.timedelta(seconds=90))
        # Reuse the already validated RC3 native application launch method.
        # Plasma uses its imported user-manager environment; Xfce uses its
        # actual LightDM X11 display and authority path.
        display_args = "${if kde then "" else "--setenv=DISPLAY=:0 --setenv=XAUTHORITY=/home/rc3test/.Xauthority"}"
        print("HP_REAL_SESSION_DISPLAY", client.succeed(as_user("systemctl --user show-environment | grep -E '^(DISPLAY|WAYLAND_DISPLAY|XAUTHORITY|XDG_SESSION_TYPE)=' || true")))
        client.succeed(as_user("systemd-run --user --collect --property=ExitType=cgroup " + display_args + " --unit hp-menu-lab gio launch " + shlex.quote(entry)))
        try:
            client.wait_until_succeeds("pgrep -u rc3test -f 'toolbox[.]py|hp-toolbox' >/dev/null", timeout=datetime.timedelta(seconds=45))
            # There is no physical HP printer in this VM; the actual toolbox
            # or its legitimate no-device dialog is the expected visible UI.
            client.wait_for_text(r"(?i)HP Device Manager|HP Device|No Installed|No HP Devices|Setup Device|Gestor de dispositivos|dispositivos HP", timeout=datetime.timedelta(seconds=90))
        finally:
            print("HP_LAUNCH_JOURNAL", client.succeed(as_user("journalctl --user -u hp-menu-lab -n 100 --no-pager")))
            client.screenshot("hp-device-manager-${desktop}")
            print("HP_DEVICE_MANAGER_SCREEN_OCR", client.get_screen_text())
        time.sleep(3)
        client.succeed("pgrep -u rc3test -f 'toolbox[.]py|hp-toolbox' >/dev/null")
        print("HP_NATIVE_DESKTOP_ENTRY_LAUNCH_PASS", entry)

    print("HP_NATIVE_GUI_OPEN_NO_PHYSICAL_PRINTER_PASS")
    assert not failures, failures
  '';
}
