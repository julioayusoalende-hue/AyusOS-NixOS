{ pkgs, desktop }:
assert builtins.elem desktop [ "kde" "xfce" ];
let
  kde = desktop == "kde";
  manager = if kde then "dolphin" else "thunar";
  scanner = if kde then "skanlite" else "simple-scan";
  # This is a disposable test-only credential for a private VM share.
  # KIO accepts an explicit URI password; GVFS deliberately prompts instead.
  smb = if kde then "smb://rc3share:ayusos-lab-only@server/ayusos" else "smb://rc3share@server/ayusos";
in pkgs.testers.runNixOSTest {
  name = "ayusos-rc3-native-${desktop}";
  enableOCR = true;
  # The real AyusOS modules set nixpkgs.config; test defaults must not lock pkgs.
  node.pkgsReadOnly = false;
  nodes = {
    client = { lib, ... }: {
      imports = [ (../modules + "/${desktop}.nix") ../modules/maintenance.nix ];
      system.stateVersion = "26.11";
      users.users.rc3test = { isNormalUser = true; uid = 1000; initialPassword = "rc3-lab-only"; };
      services.displayManager.autoLogin = { enable = true; user = "rc3test"; };
      ayusos.maintenance.enable = true;
      # Isolated VM network: do not contact any public update/Flatpak channel.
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
      environment.systemPackages = [ pkgs.cups pkgs.sane-backends pkgs.python3 ];
    };
    server = { ... }: {
      system.stateVersion = "26.11";
      virtualisation.memorySize = 512;
      users.users.rc3share.isNormalUser = true;
      environment.systemPackages = [ pkgs.samba ];
      # Only the disposable lab-server VM serves shares. The AyusOS client
      # retains its default disabled Samba server and closed inbound ports.
      services.samba = {
        enable = true;
        openFirewall = true;
        settings = {
          global = { security = "user"; "map to guest" = "Never"; };
          ayusos = {
            path = "/srv/rc3-share";
            "read only" = true;
            "browseable" = true;
            "guest ok" = false;
            "valid users" = "rc3share";
          };
        };
      };
    };
  };
  testScript = ''
    import datetime
    import shlex

    def as_user(command):
        # Native logged-in user's existing session bus/display, not root GUI.
        env = "XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "
        env += "${if kde then "WAYLAND_DISPLAY=wayland-0" else "DISPLAY=:0 XAUTHORITY=/home/rc3test/.Xauthority"}"
        return "runuser -u rc3test -- env " + env + " bash -c " + shlex.quote(command)

    display_args = "${if kde then "--setenv=WAYLAND_DISPLAY=wayland-0" else "--setenv=DISPLAY=:0 --setenv=XAUTHORITY=/home/rc3test/.Xauthority"}"

    server.start()
    server.wait_for_unit("samba.target")
    server.succeed("install -d -m755 /srv/rc3-share; printf 'AyusOS RC3 authenticated SMB fixture\\n' > /srv/rc3-share/RC3SMB.txt; chmod 644 /srv/rc3-share/RC3SMB.txt; printf 'ayusos-lab-only\\nayusos-lab-only\\n' | smbpasswd -s -a rc3share")
    client.start()
    with subtest("Installed native session"):
        if ${if kde then "True" else "False"}:
            client.wait_until_succeeds("pgrep -u rc3test plasmashell")
        else:
            client.wait_for_x()
            client.wait_until_succeeds("pgrep -u rc3test xfce4-panel")
        client.wait_until_succeeds("test -S /run/user/1000/bus")
        client.fail("ss -ltn | grep -q ':445 '" )

    with subtest("CUPS local scheduler and native scanner backend"):
        client.wait_for_unit("cups.socket")
        client.succeed("LC_ALL=C lpstat -r | grep -i running")
        client.fail("ss -ltn | grep -E '0\\.0\\.0\\.0:631|\\[::\\]:631'")
        client.succeed("install -d -o rc3test -g users /tmp/rc3-sane; printf 'test\\n' > /tmp/rc3-sane/dll.conf; cp /etc/sane-config/test.conf /tmp/rc3-sane/test.conf; chmod a+r /tmp/rc3-sane/*")
        client.succeed(as_user("SANE_CONFIG_DIR=/tmp/rc3-sane LD_LIBRARY_PATH=/etc/sane-libs scanimage -d test:0 --resolution 25 --format=pnm -x 20 -y 20 > /home/rc3test/virtual-scan.pnm"))
        client.succeed("test $(stat -c %s /home/rc3test/virtual-scan.pnm) -gt 100")
        client.succeed(as_user("systemd-run --user --collect " + display_args + " --unit rc3-scanner --setenv=SANE_CONFIG_DIR=/tmp/rc3-sane --setenv=LD_LIBRARY_PATH=/etc/sane-libs ${scanner}"))
        # Nix wraps the executable; comm can differ from its public command.
        # Check the exact user service and actual visible UI, not pgrep -x.
        client.wait_until_succeeds(as_user("systemctl --user is-active rc3-scanner.service"), timeout=datetime.timedelta(seconds=45))
        print("SCANNER_NATIVE_PROCESS", client.succeed(as_user("pid=$(systemctl --user show rc3-scanner.service -p MainPID --value); test \"$pid\" -gt 0; readlink \"/proc/$pid/exe\"")))
        try:
            client.wait_for_text(r"Skanlite|Esc.ner|[Dd]igitalizar|[Ee]scanear|[Ss]can|[Dd]ocumentos|[Dd]ispositivo", timeout=datetime.timedelta(seconds=90))
        finally:
            client.screenshot("native-scanner")
            print("SCANNER_SCREEN_OCR", client.get_screen_text())
        client.succeed(as_user("systemctl --user stop rc3-scanner.service"))

    with subtest("Actual authenticated native SMB file-manager entry point"):
        client.succeed(as_user("systemd-run --user --collect " + display_args + " --unit rc3-filemanager ${manager} ${smb}"))
        if not ${if kde then "True" else "False"}:
            # Native Thunar/GVFS asks for the password even if included in a URI.
            # Use only the synthetic lab credential and the real GUI dialogue.
            client.wait_for_text(r"Autenticaci.n requerida|Introduzca la contrase", timeout=datetime.timedelta(seconds=45))
            client.send_chars("ayusos-lab-only")
            client.send_key("ret")
        try:
            client.wait_for_text(r"(?i)RC3.?SMB", timeout=datetime.timedelta(seconds=90))
        finally:
            client.screenshot("native-authenticated-share")
            print("SMB_SCREEN_OCR", client.get_screen_text())
        # In addition to seeing the real file manager list the protected file,
        # copy the same fixture through its native client backend and compare.
        if ${if kde then "True" else "False"}:
            client.succeed(as_user("$(command -v kioclient || command -v kioclient6) copy ${smb}/RC3SMB.txt file:///home/rc3test/smb-probe.txt"))
        else:
            client.succeed(as_user("gio copy ${smb}/RC3SMB.txt /home/rc3test/smb-probe.txt"))
        client.succeed("grep -Fx 'AyusOS RC3 authenticated SMB fixture' /home/rc3test/smb-probe.txt")
        src_sha = server.succeed("sha256sum /srv/rc3-share/RC3SMB.txt").split()[0]
        dest_sha = client.succeed("sha256sum /home/rc3test/smb-probe.txt").split()[0]
        assert src_sha == dest_sha, "SMB fixture changed during native client copy"
        print("AUTHENTICATED_SMB_COPY_SHA256_PASS", src_sha)
        client.send_key("alt-f4")
        client.succeed(as_user("systemctl --user stop rc3-filemanager.service || true"))

    with subtest("Actual Thunderbird Spanish initial UI"):
        client.succeed(as_user("mkdir -p /home/rc3test/tb-probe; systemd-run --user --collect " + display_args + " --unit rc3-thunderbird thunderbird --offline --no-remote --profile /home/rc3test/tb-probe"))
        client.wait_until_succeeds(as_user("systemctl --user is-active rc3-thunderbird.service"), timeout=datetime.timedelta(seconds=45))
        try:
            client.wait_for_text(r"[Cc]orreo|[Cc]uenta|[Cc]onfigura", timeout=datetime.timedelta(minutes=2))
        finally:
            client.screenshot("native-thunderbird-es")
            print("THUNDERBIRD_SCREEN_OCR", client.get_screen_text())
        client.succeed("python3 -c 'import json; d=json.load(open(\"/home/rc3test/tb-probe/extensions.json\")); assert any(x.get(\"id\")==\"langpack-es-ES@thunderbird.mozilla.org\" and x.get(\"active\") and not x.get(\"appDisabled\") for x in d[\"addons\"])'")
        client.succeed(as_user("systemctl --user stop rc3-thunderbird.service"))
  '';
}
