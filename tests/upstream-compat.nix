{ pkgs, desktop }:
let kde = desktop=="kde"; in
pkgs.testers.runNixOSTest {
  name = "ayusos-upstream-compat-${desktop}";
  enableOCR = true;
  node.pkgsReadOnly = false;
  nodes.machine = { lib, ... }: {
    imports = [ (../modules + "/${desktop}.nix") ../modules/maintenance.nix ];
    system.stateVersion = "26.11";
    users.users.compat = { isNormalUser = true; uid=1000; initialPassword="isolated-lab-only"; };
    services.displayManager.autoLogin = { enable=true; user="compat"; };
    ayusos.maintenance.enable = true;
    systemd.services.ayusos-flathub.enable = false;
    systemd.timers.ayusos-bazaar.enable = false;
    systemd.timers.ayusos-default-flatpaks.enable = false;
    systemd.timers.ayusos-flatpak-system.enable = false;
    systemd.user.timers.ayusos-flatpak-user.enable = false;
    systemd.timers.ayusos-update.enable = false;
    systemd.timers.ayusos-cleanup.enable = false;
    virtualisation = { memorySize=4096; cores=2; graphics=true; };
    environment.systemPackages = [ pkgs.python3 pkgs.xdg-utils ];
  };
  testScript = ''
    import datetime, shlex
    machine.start()
    if ${if kde then "True" else "False"}:
        machine.wait_until_succeeds("pgrep -u compat plasmashell")
    else:
        machine.wait_for_x()
        machine.wait_until_succeeds("pgrep -u compat xfce4-panel")
    machine.wait_until_succeeds("test -S /run/user/1000/bus")
    env="XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "
    env+="${if kde then "WAYLAND_DISPLAY=wayland-0" else "DISPLAY=:0 XAUTHORITY=/home/compat/.Xauthority"}"
    def user(cmd):
        return "runuser -u compat -- env "+env+" bash -c "+shlex.quote(cmd)
    machine.succeed(user("test $(xdg-mime query default x-scheme-handler/https) = chromium-browser.desktop"))
    machine.succeed(user("systemd-run --user --collect ${if kde then "" else "--setenv=DISPLAY=:0 --setenv=XAUTHORITY=/home/compat/.Xauthority"} --unit compat-writer libreoffice --writer --norestore"))
    machine.wait_until_succeeds(user("systemctl --user is-active compat-writer.service"))
    try:
        machine.wait_for_text(r"Writer|Sin t.tulo|Untitled", timeout=datetime.timedelta(minutes=3))
    finally:
        machine.screenshot("writer-native")
        print("WRITER_NATIVE_OCR", machine.get_screen_text())
    machine.succeed(user("systemctl --user stop compat-writer.service"))
    machine.succeed(user("mkdir -p ~/compat-doc; printf 'AyusOS upstream compatibility\\n' > ~/compat-doc/probe.txt; libreoffice --headless --convert-to pdf --outdir ~/compat-doc ~/compat-doc/probe.txt; test -s ~/compat-doc/probe.pdf"))
    print("LIVE_DEFAULT_GUI_OFFICE_PASS")
    machine.succeed("test -x /run/current-system/sw/bin/ayusos-update-status")
    machine.succeed("test -x /run/current-system/sw/bin/ayusos-backup")
    machine.succeed("test ! -e /etc/ayusos/testing-channel.json")
    print("INSTALLED_UPDATE_ENTRYPOINTS_AND_NO_CHANNEL_TRUST_PASS")
  '';
}
