"""RC2 Plasma initial layout and no-risk Flatpak launcher regressions."""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/launch-bazaar.sh"
APP = "io.github.kolunmi.Bazaar"


class BazaarLauncherTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.env = dict(os.environ, PATH=f"{self.work}:{os.environ['PATH']}",
                        AYUSOS_BAZAAR_LIVE_MARKER=str(self.work / "live"),
                        AYUSOS_BAZAAR_INSTALLED_MARKER=str(self.work / "was-installed"))
        self.mock("flatpak", '''printf '%s\\0' "$@" >> calls
case "$1" in
  info) test -f "${2#--}" ;;
  run) printf '%s\\0' "$@" > run ;;
  *) exit 99 ;;
esac
''')
        self.mock("kdialog", '''printf '%s\\0' "$@" > dialog
''')

    def mock(self, name, body):
        script = self.work / name
        script.write_text(f"#!{shutil.which('bash')}\n{body}")
        script.chmod(0o755)

    def launch(self, *args):
        subprocess.run(["bash", "-euo", "pipefail", str(SCRIPT), *args],
                       cwd=self.work, env=self.env, check=True)

    def readargs(self, file):
        return (self.work / file).read_bytes().decode().rstrip("\0").split("\0")

    def assert_no_changes(self):
        self.assertEqual(self.readargs("calls"), ["info", "--user", APP, "info", "--system", APP])
        self.assertFalse((self.work / "run").exists())

    def test_pending_bazaar(self):
        self.launch()
        self.assert_no_changes()
        self.assertIn("segundo plano", self.readargs("dialog")[-1])

    def test_live(self):
        (self.work / "live").touch()
        self.launch()
        self.assert_no_changes()
        self.assertIn("Live", self.readargs("dialog")[-1])

    def test_explicit_removal_respected(self):
        (self.work / "was-installed").touch()
        self.launch()
        self.assert_no_changes()
        self.assertIn("se respetará tu decisión", self.readargs("dialog")[-1])

    def test_system_installation(self):
        (self.work / "system").touch()
        self.launch()
        self.assertEqual(self.readargs("run"), ["run", "--system", APP])
        self.assertFalse((self.work / "dialog").exists())

    def test_user_installation_and_portal(self):
        (self.work / "system").touch()
        (self.work / "user").touch()
        # Preserve whitespace and pass file/URI arguments through Flatpak's
        # standard portal forwarding convention (not via shell interpolation).
        args = ["file:///home/user/a file.flatpakref", "appstream://org.gnome.Calculator"]
        self.launch(*args)
        self.assertEqual(self.readargs("run"), ["run", "--user", "--file-forwarding",
                                                 APP, "@@u", *args, "@@"])
        self.assertFalse((self.work / "dialog").exists())


class PlasmaLayoutTests(unittest.TestCase):
    def test_initial_layout_contract(self):
        layout = (ROOT / "packages/plasma-panel.js").read_text()
        for setting in ("location = \"bottom\"", "alignment = \"center\"", "lengthMode = \"fill\"",
                        "hiding = \"none\"", "opacity = \"adaptive\"", "height = 44", "floating = false",
                        "floatingApplets = true", 'tasks.writeConfig("fill", false)'):
            self.assertIn(setting, layout)
        widgets = ["org.kde.plasma.panelspacer", "org.kde.plasma.kickoff", "org.kde.plasma.icontasks",
                   "org.kde.plasma.panelspacer", "org.kde.plasma.marginsseparator", "org.kde.plasma.systemtray",
                   "org.kde.plasma.digitalclock", "org.kde.plasma.showdesktop"]
        import re
        self.assertEqual(re.findall(r'panel\.addWidget\("([^\"]+)"\)', layout), widgets)
        self.assertEqual(layout.count('writeConfig("expanding", true)'), 2)
        self.assertIn('kickoff.writeConfig("icon", "ayusos-inicio")', layout)
        branding = (ROOT / "packages/branding.nix").read_text()
        expected = ["org.kde.dolphin.desktop", "org.kde.konsole.desktop", "chromium-browser.desktop",
                    "thunderbird.desktop", "$officeDesktop", f"{APP}.desktop", "systemsettings.desktop"]
        self.assertIn("Launchers=" + ",".join("applications:" + item for item in expected), branding)
        self.assertIn("install -m644 ${./plasma-panel.js} \"$layout\"", branding)

    def test_bazaar_asset_integrity_and_desktop_identity(self):
        assets = ROOT / "assets/bazaar-panel"
        for name, digest in {f"{APP}.svg": "185aee876fc16e749a7dd0b9b435d0cd9146c0426133312f3aa92ecd15d106cb",
                             f"{APP}.Source.svg": "86a25b41fe396e85f6efc4642d3be88f37a7e98e62f565a68b537ba98fff405d"}.items():
            path = assets / name
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
            ET.parse(path)
        desktop = (ROOT / "packages/bazaar-panel.nix").read_text()
        self.assertIn(f'desktopId = "{APP}"', desktop)
        self.assertIn('"$out/share/applications/${desktopId}.desktop"', desktop)
        self.assertIn('X-Flatpak=${desktopId}', desktop)
        self.assertIn('Exec=${launcher}/bin/ayusos-launch-bazaar %U', desktop)
        self.assertNotIn("sudo", SCRIPT.read_text())


if __name__ == "__main__":
    unittest.main()
