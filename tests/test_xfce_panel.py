"""Vendor Xfce panel/Docklike layout and safe Bazar launcher regressions.

The optional installed-share check validates real Nix package outputs rather
than inventing desktop IDs; run it from an ISO/system closure or installed VM.
"""
from configparser import ConfigParser
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
XML = ROOT / "config/xfce-panel.xml"
RC = ROOT / "config/xfce-docklike.rc"
SCRIPT = ROOT / "scripts/launch-bazaar.sh"
APP = "io.github.kolunmi.Bazaar"
PINS = ["thunar", "xfce4-terminal", "chromium-browser", "thunderbird", "@office@", APP, "xfce-settings-manager"]


def prop(root, name):
    node = root.find(f'property[@name="{name}"]')
    if node is None:
        raise AssertionError(f"missing XML property {name}")
    return node


def cfg_value(root, name, typ):
    node = prop(root, name)
    if node.get("type") != typ:
        raise AssertionError(f"wrong XML type {name}: {node.get('type')}")
    return node.get("value")


def read_rc(path):
    parser = ConfigParser(interpolation=None)
    parser.optionxform = str  # GLib key files are case sensitive.
    parser.read(path, encoding="utf-8")
    return parser["user"]


class XfceLayoutTests(unittest.TestCase):
    def test_single_bottom_fullwidth_panel(self):
        root = ET.parse(XML).getroot()
        self.assertEqual(root.attrib, {"name": "xfce4-panel", "version": "1.0"})
        self.assertEqual(cfg_value(root, "configver", "int"), "2")
        panels = prop(root, "panels")
        self.assertEqual([x.get("value") for x in panels.findall("value")], ["1"])
        self.assertEqual([x.get("name") for x in panels.findall("property") if x.get("name").startswith("panel-")], ["panel-1"])
        self.assertEqual(cfg_value(panels, "dark-mode", "bool"), "true")
        panel = prop(panels, "panel-1")
        for name, typ, value in [("position", "string", "p=10;x=0;y=0"), ("position-locked", "bool", "true"),
                                 ("mode", "uint", "0"), ("nrows", "uint", "1"), ("size", "uint", "44"),
                                 ("icon-size", "uint", "32"), ("length", "double", "100"),
                                 ("length-adjust", "bool", "false"), ("autohide-behavior", "uint", "0"),
                                 ("span-monitors", "bool", "false"), ("enable-struts", "bool", "true"),
                                 ("background-style", "uint", "0")]:
            with self.subTest(name=name):
                self.assertEqual(cfg_value(panel, name, typ), value)

    def test_compact_group_and_right_tray(self):
        root = ET.parse(XML).getroot()
        panel = prop(prop(root, "panels"), "panel-1")
        ids = [x.get("value") for x in prop(panel, "plugin-ids").findall("value")]
        self.assertEqual(ids, ["9"] + [str(i) for i in range(1, 9)])
        plugins = prop(root, "plugins")
        self.assertEqual([cfg_value(plugins, "plugin-" + i, "string") for i in ids],
                         ["ayusos-balance-spacer", "separator", "applicationsmenu", "docklike", "separator", "systray", "pulseaudio", "clock", "showdesktop"])
        self.assertEqual(len(plugins.findall("property")), len(ids))
        for i in (1, 4):
            spacer = prop(plugins, f"plugin-{i}")
            self.assertEqual(cfg_value(spacer, "expand", "bool"), "true")
            self.assertEqual(cfg_value(spacer, "style", "uint"), "0")
        menu = prop(plugins, "plugin-2")
        self.assertEqual(cfg_value(menu, "button-icon", "string"), "ayusos-inicio")
        self.assertEqual(cfg_value(menu, "show-button-title", "bool"), "false")
        tray = prop(plugins, "plugin-5")
        self.assertEqual(cfg_value(tray, "icon-size", "int"), "22")
        balance = prop(plugins, "plugin-9")
        self.assertEqual(cfg_value(balance, "width-at-44", "int"), "190")
        theme = (ROOT / "packages/xfce-theme.nix").read_text()
        self.assertIn("#pulseaudio-button image { -gtk-icon-transform: scale(0.6875); }", theme)
        clock = prop(plugins, "plugin-7")
        self.assertEqual(cfg_value(clock, "mode", "uint"), "2")
        self.assertEqual(cfg_value(clock, "digital-layout", "uint"), "1")
        self.assertEqual(cfg_value(clock, "digital-time-format", "string"), "%H:%M")
        self.assertEqual(cfg_value(clock, "digital-date-format", "string"), "%d/%m/%y")

    def test_pins_and_no_global_shortcut_override(self):
        rc = read_rc(RC)
        self.assertEqual(rc["pinned"].rstrip(";").split(";"), PINS)
        self.assertEqual(len(set(PINS)), len(PINS))
        self.assertNotIn(".desktop", rc["pinned"])
        self.assertTrue(rc.getboolean("forceIconSize"))
        self.assertEqual(rc.getint("iconSize"), 32)
        self.assertTrue(rc.getboolean("indicatorColorFromTheme"))
        self.assertFalse(rc.getboolean("keyComboActive"))
        self.assertFalse(rc.getboolean("keyAloneActive"))

    def test_vendor_only_no_home_configuration_rewrite(self):
        module = (ROOT / "modules/xfce.nix").read_text()
        self.assertIn('environment.etc."xdg/xfce4/panel/default.xml".source = ../config/xfce-panel.xml;', module)
        self.assertIn('environment.etc."xdg/xfce4/panel/docklike.rc".source', module)
        self.assertIn('xfce4-docklike-plugin', module)
        self.assertIn('import ../packages/xfce-balance-spacer.nix', module)
        self.assertIn('desktop = "xfce"', module)
        # Do not impose channel defaults or overwrite existing user layouts.
        self.assertNotIn('xfce-perchannel-xml/xfce4-panel.xml', module)
        self.assertNotIn('autostart/ayusos-xfce-panel', module)
        branding = (ROOT / "packages/branding.nix").read_text()
        self.assertIn("--replace-fail '@office@' \"''${officeDesktop%.desktop}\"", branding)
        self.assertIn("org.kde.dolphin dolphin org.xfce.thunar thunar system-file-manager", branding)
        self.assertIn('folder-teal.svg', branding)
        package = (ROOT / "packages/bazaar-panel.nix").read_text()
        self.assertIn('if desktop == "xfce" then [ pkgs.zenity ] else [ pkgs.kdePackages.kdialog ]', package)
        self.assertIn('desktopId = "' + APP + '"', package)


class XfceBazaarTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}",
                        AYUSOS_BAZAAR_DIALOG="zenity", AYUSOS_BAZAAR_LIVE_MARKER=str(self.root / "live"),
                        AYUSOS_BAZAAR_INSTALLED_MARKER=str(self.root / "was-installed"))
        self.mock("flatpak", '''printf '%s\\0' "$@" >> calls
case "$1" in
  info) test -f "${2#--}" ;;
  run) printf '%s\\0' "$@" > run ;;
  *) exit 99 ;;
esac
''')
        self.mock("zenity", '''printf '%s\\0' "$@" > dialog
''')
        self.mock("kdialog", 'touch unexpected-kde; exit 99\n')

    def mock(self, name, body):
        script = self.root / name
        script.write_text(f"#!{shutil.which('bash')}\n{body}")
        script.chmod(0o755)

    def launch(self, *args):
        subprocess.run(["bash", "-euo", "pipefail", str(SCRIPT), *args], cwd=self.root, env=self.env, check=True)
        self.assertFalse((self.root / "unexpected-kde").exists())

    def readargs(self, path):
        return (self.root / path).read_bytes().decode().rstrip("\0").split("\0")

    def test_pending_live_and_user_removal_use_gtk_dialog_only(self):
        for marker, text in [(None, "segundo plano"), ("live", "sesión Live"), ("was-installed", "se respetará tu decisión")]:
            with self.subTest(marker=marker):
                for name in ("calls", "run", "dialog", "live", "was-installed"):
                    (self.root / name).unlink(missing_ok=True)
                if marker is not None:
                    (self.root / marker).touch()
                self.launch()
                self.assertEqual(self.readargs("calls"), ["info", "--user", APP, "info", "--system", APP])
                self.assertFalse((self.root / "run").exists())
                dialog = self.readargs("dialog")
                self.assertIn("--info", dialog)
                self.assertIn("--no-markup", dialog)
                self.assertIn(text, dialog[-1])

    def test_actual_bazaar_launch_with_document_portal(self):
        (self.root / "system").touch()
        args = ["file:///home/user/a file.flatpakref", "appstream://org.gnome.Calculator"]
        self.launch(*args)
        self.assertEqual(self.readargs("run"), ["run", "--system", "--file-forwarding", APP, "@@u", *args, "@@"])
        self.assertFalse((self.root / "dialog").exists())
        (self.root / "user").touch()
        self.launch()
        self.assertEqual(self.readargs("run"), ["run", "--user", APP])
        self.assertFalse((self.root / "dialog").exists())


@unittest.skipUnless(os.environ.get("AYUSOS_XFCE_SYSTEM_SHARE"), "real installed/system share paths not provided")
class InstalledXfceTests(unittest.TestCase):
    def test_real_desktop_ids_and_plugins(self):
        share = Path(os.environ["AYUSOS_XFCE_SYSTEM_SHARE"])
        rc = read_rc(Path(os.environ.get("AYUSOS_XFCE_DOCKLIKE_RC", "/etc/xdg/xfce4/panel/docklike.rc")))
        pins = rc["pinned"].rstrip(";").split(";")
        self.assertEqual(len(pins), len(PINS))
        self.assertIn(pins[4], ("startcenter", "libreoffice-startcenter"))
        self.assertEqual(pins[:4] + pins[5:], PINS[:4] + PINS[5:])
        for ident in pins:
            with self.subTest(ident=ident):
                path = share / "applications" / (ident + ".desktop")
                self.assertTrue(path.is_file(), path)
                desktop = ConfigParser(interpolation=None, strict=False)
                desktop.read(path, encoding="utf-8")
                self.assertEqual(desktop["Desktop Entry"]["Type"], "Application")
                self.assertTrue(desktop["Desktop Entry"].get("Exec"))
        for plugin in ("docklike", "pulseaudio", "ayusos-balance-spacer"):
            self.assertTrue((share / "xfce4/panel/plugins" / (plugin + ".desktop")).is_file(), plugin)
        spacer = share.parent / "lib/xfce4/panel/plugins/libayusos-balance-spacer.so"
        self.assertTrue(spacer.is_file(), spacer)
        apps = share / "icons/AyusOS/128x128/apps"
        self.assertEqual((apps / "org.xfce.thunar.svg").resolve().name, "folder-teal.svg")
        self.assertTrue((apps / "org.xfce.thunar.svg").is_file())
        path = share / "applications" / (APP + ".desktop")
        desktop = ConfigParser(interpolation=None, strict=False)
        desktop.read(path, encoding="utf-8")
        self.assertEqual(desktop["Desktop Entry"]["X-Flatpak"], APP)
        wrapper = Path(shlex.split(desktop["Desktop Entry"]["Exec"])[0])
        script = wrapper.read_text()
        self.assertIn('export AYUSOS_BAZAAR_DIALOG=zenity', script)
        runtime = next(line for line in script.splitlines() if line.startswith("export PATH="))
        self.assertIn("zenity", runtime)
        self.assertNotIn("kdialog", runtime)


if __name__ == "__main__":
    unittest.main()
