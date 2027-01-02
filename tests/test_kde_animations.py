"""Check RC2's mutable Plasma animation defaults and its generated kdeglobals."""

import configparser
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def read_config(path):
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    parser.read(path)
    return parser


class PlasmaAnimationDefaultsTests(unittest.TestCase):
    def test_selected_effects_are_exclusive(self):
        path = ROOT / "config/kwinrc"
        cfg = read_config(path)
        choices = [
            ("scale", "glide", "fade"),
            ("maximize",),
            ("magiclamp", "squash"),
            ("fullscreen",),
            ("windowaperture", "eyeonscreen"),
            ("slide", "fadedesktop"),
        ]
        for selected, *alternatives in choices:
            with self.subTest(effect=selected):
                self.assertTrue(cfg.getboolean("Plugins", selected + "Enabled"))
                for alternative in alternatives:
                    self.assertFalse(cfg.getboolean("Plugins", alternative + "Enabled"))
        # Do not impose a new policy for popups or make the keys immutable.
        self.assertNotIn("fadingpopupsEnabled", cfg["Plugins"])
        self.assertNotIn("[$i]", path.read_text())

    def test_window_scale_values(self):
        cfg = read_config(ROOT / "config/kwinrc")
        self.assertEqual(cfg.getint("Effect-scale", "Duration"), 150)
        self.assertEqual(cfg.getfloat("Effect-scale", "InScale"), 0.8)
        self.assertEqual(cfg.getfloat("Effect-scale", "OutScale"), 0.8)

    def test_magiclamp_duration_distinct_from_scale(self):
        cfg = read_config(ROOT / "config/kwinrc")
        self.assertEqual(cfg.getint("Effect-magiclamp", "AnimationDuration"), 100)
        self.assertEqual(cfg.getint("Effect-scale", "Duration"), 150)
        self.assertNotIn("[$i]", (ROOT / "config/kwinrc").read_text())

    def test_actual_kdeglobals_generator_preserves_branding(self):
        module = (ROOT / "modules/kde.nix").read_text()
        marker = 'kdeglobals = pkgs.runCommand "ayusos-kdeglobals" {} \'\'\n'
        self.assertIn(marker, module)
        script = module.split(marker, 1)[1].split("\n  '';", 1)[0]
        self.assertIn('environment.etc."xdg/kdeglobals".source = kdeglobals;', module)
        self.assertIn('environment.etc."xdg/kwinrc".source = ../config/kwinrc;', module)
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            path = root / "branding/etc/xdg/kdeglobals"
            path.parent.mkdir(parents=True)
            # Emulate the already packaged branding defaults (Konsole replacement).
            original = (ROOT / "assets/rolling/kdeglobals").read_text().replace(
                "TerminalApplication=ghostty", "TerminalApplication=konsole"
            ).replace(
                "TerminalService=com.mitchellh.ghostty.desktop",
                "TerminalService=org.kde.konsole.desktop",
            )
            path.write_text(original)
            out = root / "kdeglobals"
            subprocess.run(
                ["bash", "-e", "-c", script.replace("${branding}", str(root / "branding"))],
                env={**os.environ, "out": str(out)},
                check=True,
            )
            self.assertEqual(out.read_text(), original.replace(
                "[KDE]\n", "[KDE]\nAnimationDurationFactor=0.5\n"
            ))
            # Confirm source integrity and standard user-overridable INI syntax.
            self.assertEqual(path.read_text(), original)
            self.assertEqual(read_config(out).getfloat("KDE", "AnimationDurationFactor"), 0.5)


if __name__ == "__main__":
    unittest.main()
