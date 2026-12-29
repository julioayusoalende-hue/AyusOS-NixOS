"""Verify imported artwork integrity and exact wallpaper packaging."""
from pathlib import Path
import hashlib
import json
import subprocess
import tempfile
import struct
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[1]
source = root / "assets/rolling"
manifest = json.loads((source / "provenance.json").read_text())
for name, digest in manifest["files"].items():
    assert hashlib.sha256((source / name).read_bytes()).hexdigest() == digest, name
default = root / "assets/quietud-de-jade"
for name, record in json.loads((default / "provenance.json").read_text())["images"].items():
    data = (default / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == record["sha256"], name
    assert struct.unpack(">II", data[16:24]) == (3840, 2160), name
    assert (record["width"], record["height"]) == (3840, 2160), name
metadata = json.loads((default / "provenance.json").read_text())
for name, digest in metadata["svg_sha256"].items():
    assert hashlib.sha256((default / name).read_bytes()).hexdigest() == digest, name
ns = {"s": "http://www.w3.org/2000/svg"}
roots = [ET.parse(default / (v + ".svg")).getroot() for v in ["claro", "oscuro"]]
for svg in roots:
    assert svg.attrib["viewBox"] == "0 0 3840 2160"
    # Only the small official emblem may be raster; the background is geometry.
    raster = svg.findall("s:image", ns)
    assert len(raster) == 1 and raster[0].attrib["width"] == "160"
assert [p.attrib["d"] for p in roots[0].findall("s:path", ns)] == [p.attrib["d"] for p in roots[1].findall("s:path", ns)]
scratch = root.parent / "scratch"
scratch.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=scratch) as work:
    out = Path(work)
    subprocess.run(["python3", str(root / "packages/wallpapers.py"), str(source), str(out), str(default)], check=True)
    assert len(list(out.glob("*/metadata.json"))) == 13
    assert len(list(out.glob("*/contents/*/*.jpg"))) == 24
    assert len(list(out.glob("*/contents/*/*.png"))) == 2
    for pair in [default, source / "cumbre-de-jade", *sorted((source / "wallpapers").iterdir())]:
        identity = "org.ayusos.wallpaper." + pair.name
        for variant, directory in [("claro", "images"), ("oscuro", "images_dark")]:
            extension = ".png" if pair == default else ".jpg"
            assert (out / identity / "contents" / directory / (("3840x2160" if pair == default else "wallpaper") + extension)).read_bytes() == (pair / (variant + extension)).read_bytes()
print(f"OK: {len(manifest['files'])} recursos originales; 13 parejas empaquetadas sin cambios.")
