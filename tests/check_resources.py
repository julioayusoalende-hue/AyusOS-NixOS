"""Verify imported artwork integrity and exact wallpaper packaging."""
from pathlib import Path
import hashlib
import json
import runpy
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

# Expected encoded dimensions checked independently from the original JPEG headers.
expected_sizes = {
    "quietud-de-jade": (3840, 2160),
    "cumbre-de-jade": (3840, 2160),
    "anillo-de-bruma": (1672, 941),
    "falla-de-jade": (1672, 941),
    **dict.fromkeys([
        "blason-ayuso", "costa-del-flysch", "lavanda-de-la-alcarria",
        "madrid-gran-via", "patio-de-azahar", "pulso-de-terminal",
        "teide-de-obsidiana", "tempestad", "templario",
    ], (2560, 1440)),
}

jpeg_size = runpy.run_path(str(root / "packages/wallpapers.py"))["jpeg_size"]


def jpeg_fixture(marker, width, height):
    # One component, 8-bit precision, minimal valid SOF header; no decoded pixels.
    return (b"\xff\xd8\xff" + bytes([marker]) + b"\x00\x0b\x08"
            + height.to_bytes(2, "big") + width.to_bytes(2, "big")
            + b"\x01\x01\x11\x00")

scratch = root.parent / "scratch"
scratch.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=scratch) as work:
    out = Path(work)
    subprocess.run(["python3", str(root / "packages/wallpapers.py"), str(source), str(out), str(default)], check=True)
    assert len(list(out.glob("*/metadata.json"))) == 13
    assert len(list(out.glob("*/contents/*/*.jpg"))) == 24
    assert len(list(out.glob("*/contents/*/*.png"))) == 2
    pairs = [default, source / "cumbre-de-jade", *sorted((source / "wallpapers").iterdir())]
    assert set(pair.name for pair in pairs) == expected_sizes.keys()
    for pair in pairs:
        identity = "org.ayusos.wallpaper." + pair.name
        meta = json.loads((out / identity / "metadata.json").read_text())
        assert meta["KPlugin"]["Id"] == identity
        width, height = expected_sizes[pair.name]
        for variant, directory in [("claro", "images"), ("oscuro", "images_dark")]:
            extension = ".png" if pair == default else ".jpg"
            original = pair / (variant + extension)
            if extension == ".jpg":
                assert jpeg_size(original) == (width, height), original
            image = out / identity / "contents" / directory / f"{width}x{height}{extension}"
            assert image.read_bytes() == original.read_bytes(), image
    fixture = out / "geometry.jpg"
    for marker in (0xC0, 0xC2):
        fixture.write_bytes(jpeg_fixture(marker, 1672, 941))
        assert jpeg_size(fixture) == (1672, 941)
    for malformed in (
        b"not a jpeg",
        b"\xff\xd8\xff\xd9",
        b"\xff\xd8\xff\xc0\x00\x0b\x08",
        jpeg_fixture(0xC0, 0, 941),
        b"\xff\xd8\xff\xe0\x00\x01",
    ):
        fixture.write_bytes(malformed)
        try:
            jpeg_size(fixture)
        except ValueError as error:
            assert str(fixture) in str(error) and "JPEG inválido" in str(error)
        else:
            raise AssertionError("JPEG inválido aceptado")
    fixture.unlink()
print(f"OK: {len(manifest['files'])} recursos originales; 13 parejas empaquetadas sin cambios.")
