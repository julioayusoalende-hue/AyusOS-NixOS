"""Package the original light/dark images without recompressing them."""
import json
from pathlib import Path
import shutil
import sys

# JPEG start-of-frame markers that carry the encoded width and height.
SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB,
       0xCD, 0xCE, 0xCF}


def jpeg_size(path):
    """Read the dimensions without decoding or recompressing the image."""
    def fail(reason):
        raise ValueError(f"{path}: JPEG inválido ({reason})")

    with path.open("rb") as f:
        if f.read(2) != b"\xff\xd8":
            fail("falta SOI")
        while True:
            if f.read(1) != b"\xff":
                fail("marcador de tamaño no encontrado")
            marker = f.read(1)
            while marker == b"\xff":
                marker = f.read(1)
            if not marker or marker in (b"\x00", b"\xd9", b"\xda"):
                fail("falta SOF antes de los datos de imagen")
            code = marker[0]
            if code == 0x01 or 0xD0 <= code <= 0xD7:
                continue
            raw = f.read(2)
            if len(raw) != 2 or (length := int.from_bytes(raw, "big")) < 2:
                fail("longitud de segmento inválida")
            data = f.read(length - 2)
            if len(data) != length - 2:
                fail("segmento truncado")
            if code in SOF:
                if len(data) < 6 or not data[5] or len(data) != 6 + 3 * data[5]:
                    fail("SOF inválido")
                height = int.from_bytes(data[1:3], "big")
                width = int.from_bytes(data[3:5], "big")
                if not width or not height:
                    fail("dimensiones nulas")
                return width, height


def main():
    source, target, default = map(Path, sys.argv[1:])
    for pair in [default, source / "cumbre-de-jade", *sorted((source / "wallpapers").iterdir())]:
        if not pair.is_dir():
            continue
        # Nix prefixes individually imported source paths with a store hash.
        name = "quietud-de-jade" if pair == default else pair.name
        identity = "org.ayusos.wallpaper." + name
        dest = target / identity
        for variant, directory in [("claro", "images"), ("oscuro", "images_dark")]:
            out = dest / "contents" / directory
            out.mkdir(parents=True, exist_ok=True)
            extension = ".png" if pair == default else ".jpg"
            image = pair / (variant + extension)
            # Plasma selects the preferred package image by parsing its filename.
            name_px = "3840x2160" if pair == default else "x".join(map(str, jpeg_size(image)))
            shutil.copyfile(image, out / (name_px + extension))
        (dest / "metadata.json").write_text(json.dumps({"KPlugin": {
            "Id": identity, "Name": "AyusOS · " + name.replace("-", " ").title(),
            "Authors": [{"Name": "AyusOS"}]}}))


if __name__ == "__main__":
    main()
