"""Package the original light/dark images without recompressing them."""
import json
from pathlib import Path
import shutil
import sys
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
        shutil.copyfile(pair / (variant + extension), out / (("3840x2160" if pair == default else "wallpaper") + extension))
    (dest / "metadata.json").write_text(json.dumps({"KPlugin": {
        "Id": identity, "Name": "AyusOS · " + name.replace("-", " ").title(),
        "Authors": [{"Name": "AyusOS"}]}}))
