{ pkgs }:
pkgs.testers.runNixOSTest {
  name = "ayusos-native-kde-corrections";
  enableOCR = true;
  node.pkgsReadOnly = false;
  nodes.client = { lib, ... }: {
    imports = [ ../modules/kde.nix ../modules/maintenance.nix ];
    system.stateVersion = "26.11";
    users.users.rc3test = { isNormalUser = true; uid = 1000; initialPassword = "rc3-lab-only"; };
    services.displayManager.autoLogin = { enable = true; user = "rc3test"; };
    ayusos.maintenance.enable = true;
    # Disposable VM only, never contacts production update/Flatpak routes.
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
    # Upstream KWin's explicit test-only switch permits animations on the
    # software-rendered disposable QEMU guest. Never set in product modules.
    environment.sessionVariables.KWIN_EFFECTS_FORCE_ANIMATIONS = "1";
    environment.systemPackages = [ pkgs.kdePackages.kconfig pkgs.python3 ];
  };
  testScript = ''
    import csv
    import datetime
    import io
    import json
    import pathlib
    import re
    import shlex
    import struct
    import subprocess
    import time
    import unicodedata
    from typing import cast

    def as_user(command):
        return "runuser -u rc3test -- env XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus WAYLAND_DISPLAY=wayland-0 bash -c " + shlex.quote(command)

    def bus(args):
        raw = client.succeed(as_user("busctl --user --json=short " + args))
        return json.loads(raw)["data"][0]

    def script(js):
        return bus("call org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell evaluateScript s " + shlex.quote(js))

    def panel():
        return json.loads(script('var p=panels()[0];var tasks=p.widgets().filter(w=>w.type==="org.kde.plasma.icontasks")[0];tasks.currentConfigGroup=["General"];print(JSON.stringify({location:p.location, alignment:p.alignment, lengthMode:p.lengthMode, hiding:p.hiding, opacity:p.opacity, height:p.height, floating:p.floating, floatingApplets:p.floatingApplets, widgets:p.widgets().map(w=>w.type), launchers:String(tasks.readConfig("launchers"))}));'))

    def normalize(s):
        return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))

    def screen_words(name):
        client.screenshot(name)
        path = pathlib.Path(client.out_dir) / (name + ".png")
        w, h = struct.unpack(">II", path.read_bytes()[16:24])
        tsv = subprocess.check_output(["tesseract", str(path), "-", "--psm", "11", "tsv"], text=True)
        words = [r for r in csv.DictReader(io.StringIO(tsv), delimiter="\t") if r["text"].strip()]
        return w, h, words

    def mouse_click(x, y, w, h):
        # QEMU test VM uses a USB tablet, so this is absolute guest-screen input.
        sx, sy = round(32767*x/(w-1)), round(32767*y/(h-1))
        assert client.qmp_client is not None
        client.qmp_client.send("input-send-event", cast(dict[str, str], {"events":[
            {"type":"abs","data":{"axis":"x","value":sx}},
            {"type":"abs","data":{"axis":"y","value":sy}}]}))
        client.qmp_client.send("input-send-event", cast(dict[str, str], {"events":[{"type":"btn","data":{"down":True,"button":"left"}}]}))
        client.qmp_client.send("input-send-event", cast(dict[str, str], {"events":[{"type":"btn","data":{"down":False,"button":"left"}}]}))
        time.sleep(0.7)

    client.start()
    client.wait_until_succeeds("pgrep -u rc3test plasmashell")
    client.wait_until_succeeds("test -S /run/user/1000/bus")
    client.wait_until_succeeds(as_user("busctl --user list | grep -F org.kde.plasmashell && busctl --user list | grep -F org.kde.KWin"))
    client.wait_until_succeeds(as_user("busctl --user call org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell evaluateScript s 'print(panels().length);' | grep -F '1'"))
    time.sleep(4)

    failures = []
    read = lambda group, key, file="kwinrc": client.succeed(as_user("kreadconfig6 --file " + file + " --group " + group + " --key " + key)).strip()

    try:
        with subtest("Native Plasma panel and pinned launchers"):
            state = panel()
            print("NATIVE_PANEL_STATE", json.dumps(state, sort_keys=True))
            expected = dict(location="bottom", alignment="center", lengthMode="fill", hiding="none", opacity="adaptive", height=44, floating=False, floatingApplets=True)
            for k, v in expected.items():
                assert state[k] == v, (k, state[k], v)
            assert state["widgets"] == ["org.kde.plasma.panelspacer", "org.kde.plasma.kickoff", "org.kde.plasma.icontasks", "org.kde.plasma.panelspacer", "org.kde.plasma.marginsseparator", "org.kde.plasma.systemtray", "org.kde.plasma.digitalclock", "org.kde.plasma.showdesktop"]
            launchers = state["launchers"]
            ordered = ["org.kde.dolphin.desktop", "org.kde.konsole.desktop", "chromium-browser.desktop", "thunderbird.desktop", "startcenter.desktop", "io.github.kolunmi.Bazaar.desktop", "systemsettings.desktop"]
            # LibreOffice's actual desktop ID can have its package-specific prefix.
            positions = [launchers.find(x) for x in ordered]
            assert min(positions) >= 0 and positions == sorted(positions), launchers
            client.screenshot("native-panel-default")
            client.succeed(as_user("busctl --user set-property org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell editMode b true"))
            script('panels()[0].showConfigurationInterface();')
            try:
                client.wait_for_text(r"(?i)solo\s+mini(?:.*aplicaciones)?|applets\s+only", timeout=datetime.timedelta(seconds=45))
            finally:
                client.screenshot("native-panel-applets-only-ui")
                print("PANEL_UI_OCR", client.get_screen_text())
            client.send_key("esc")
            script('print("ready");')
            client.succeed(as_user("busctl --user set-property org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell editMode b false"))
            print("NATIVE_PANEL_FLOATING_APPLETS_ONLY_PASS")

    except Exception as exc:
        print("PANEL_NATIVE_FAIL", repr(exc))
        failures.append("PANEL")
    finally:
        client.succeed(as_user("busctl --user set-property org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell editMode b false || true"))

    try:
        with subtest("Native KWin active Magic Lamp duration and accessibility defaults"):
            assert read("Effect-magiclamp", "AnimationDuration") == "100"
            assert read("Effect-scale", "Duration") == "150"
            assert float(read("Effect-scale", "InScale")) == 0.8
            assert float(read("Effect-scale", "OutScale")) == 0.8
            assert float(read("KDE", "AnimationDurationFactor", "kdeglobals")) == 0.5
            kwin_pid = int(bus("call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus GetConnectionUnixProcessID s org.kde.KWin"))
            client.succeed(f"grep -azFx 'KWIN_EFFECTS_FORCE_ANIMATIONS=1' /proc/{kwin_pid}/environ")
            effects = {k:bus("call org.kde.KWin /Effects org.kde.kwin.Effects isEffectLoaded s " + k) for k in ("magiclamp","scale","maximize","fullscreen","windowaperture","slide","squash")}
            print("NATIVE_KWIN_EFFECTS", json.dumps(effects, sort_keys=True))
            assert effects == {"magiclamp":True,"scale":True,"maximize":True,"fullscreen":True,"windowaperture":True,"slide":True,"squash":False}
            client.succeed(as_user("systemd-run --user --collect --unit rc3-animations systemsettings kcm_animations"))
            client.wait_for_text(r"(?i)animaciones|animations", timeout=datetime.timedelta(seconds=90))
            client.send_key("alt-f10")
            client.wait_for_text(r"(?i)l.mpara\s+m.gica|magic\s+lamp", timeout=datetime.timedelta(seconds=45))
            width, height, words = screen_words("native-animation-settings")
            lamp = next((r for r in words if "lampara" in normalize(r["text"]) or normalize(r["text"]) == "magic"), None)
            assert lamp, words
            # Open the native combo, then focus its trailing Configure button via
            # Tab. The same button opens the exact KWin config dialog in the photo.
            x = int(lamp["left"]) + int(lamp["width"])//2
            y = int(lamp["top"]) + int(lamp["height"])//2
            mouse_click(x,y,width,height)
            client.send_key("esc")
            client.send_key("tab")
            client.send_key("spc")
            try:
                client.wait_for_text(r"(?i)100\s+milisegundos|100\s+milliseconds", timeout=datetime.timedelta(seconds=25))
            except Exception:
                # Some Qt styles only focus text rather than the gear. Use the
                # rightmost native trailing button along the observed same row.
                # No value is changed by this fallback; all assertions below re-read.
                for rx in (width-40, width-60, width-80, width-100, width-120):
                    mouse_click(rx,y,width,height)
                    if re.search(r"(?i)100\s+milisegundos|100\s+milliseconds", client.get_screen_text()):
                        break
                client.wait_for_text(r"(?i)100\s+milisegundos|100\s+milliseconds", timeout=datetime.timedelta(seconds=25))
            finally:
                client.screenshot("native-magiclamp-100ms-dialog")
                print("MAGICLAMP_UI_OCR", client.get_screen_text())
            assert read("Effect-magiclamp", "AnimationDuration") == "100"
            assert read("Effect-scale", "Duration") == "150"
            client.send_key("esc")
            client.succeed(as_user("systemctl --user stop rc3-animations.service || true"))
            print("NATIVE_KWIN_MAGICLAMP_100MS_UI_PASS")

    except Exception as exc:
        print("ANIMATIONS_NATIVE_FAIL", repr(exc))
        failures.append("ANIMATIONS")
    finally:
        client.succeed(as_user("systemctl --user stop rc3-animations.service || true"))

    try:
        with subtest("User override and existing layout remain customizable"):
            client.succeed(as_user("kwriteconfig6 --file kwinrc --group Effect-magiclamp --key AnimationDuration 200; kwriteconfig6 --file kdeglobals --group KDE --key AnimationDurationFactor 0"))
            assert read("Effect-magiclamp", "AnimationDuration") == "200"
            assert float(read("KDE", "AnimationDurationFactor", "kdeglobals")) == 0
            script('var p=panels()[0];p.floating=true;p.height=52;')
            state = panel()
            assert state["floating"] is True and state["height"] == 52
            client.succeed(as_user("systemctl --user restart plasma-plasmashell.service"))
            client.wait_until_succeeds(as_user("busctl --user list | grep -F org.kde.plasmashell"))
            time.sleep(4)
            state = panel()
            assert state["floating"] is True and state["height"] == 52, state
            assert read("Effect-magiclamp", "AnimationDuration") == "200"
            assert float(read("KDE", "AnimationDurationFactor", "kdeglobals")) == 0
            client.screenshot("native-existing-user-customized")
            print("NATIVE_EXISTING_USER_OVERRIDE_PASS")
    except Exception as exc:
        print("USER_OVERRIDE_NATIVE_FAIL", repr(exc))
        failures.append("USER_OVERRIDE")
    finally:
        pass

    assert not failures, failures
  '';
}
