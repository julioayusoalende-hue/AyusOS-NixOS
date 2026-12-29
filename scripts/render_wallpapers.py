"""Draw original SVG artwork and rasterize directly at UHD, never upscale pixels.

Dependency: CairoSVG 2.9.1. Run from any directory: python scripts/render_wallpapers.py
The only embedded raster is the official 256px logo, displayed at 160px in UHD.
"""
from pathlib import Path
import base64
import hashlib
import json
import struct
import cairosvg

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'assets/quietud-de-jade'
PALETTES = {
    'claro': {
        'sky1': '#faf3e6', 'sky2': '#dbe6dc', 'glow': '#fff9ed',
        'far1': '#c5d8c8', 'far2': '#accbb9',
        'lake1': '#dee7d6', 'lake2': '#b3d1c2',
        'back1': '#bbd7c3', 'back2': '#7fb89e',
        'front1': '#419a77', 'front2': '#14634d', 'edge': '#e0edda',
    },
    'oscuro': {
        'sky1': '#081b18', 'sky2': '#0c2520', 'glow': '#163b30',
        'far1': '#163c33', 'far2': '#12352c',
        'lake1': '#153b32', 'lake2': '#0c2b24',
        'back1': '#235044', 'back2': '#102f27',
        'front1': '#1a5741', 'front2': '#061c15', 'edge': '#3b7961',
    },
}
LOGO = base64.b64encode((DEST / 'ayusos-logo.png').read_bytes()).decode()
for variant, c in PALETTES.items():
    # Both variants share exactly the same geometry; only the palette changes.
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="3840" height="2160" viewBox="0 0 3840 2160">
<title>AyusOS · Quietud de Jade · {variant}</title>
<desc>Original vector artwork: soft jade contours, open sky and still water. UHD rendering without raster enlargement. Official AyusOS emblem embedded at smaller than its original size.</desc>
<defs>
 <linearGradient id="sky" x1="0" y1="0" x2="1" y2="0.85">
  <stop stop-color="{c['sky1']}"/><stop offset="1" stop-color="{c['sky2']}"/>
 </linearGradient>
 <radialGradient id="glow" cx="0.14" cy="0.25" r="0.9">
  <stop stop-color="{c['glow']}" stop-opacity="0.65"/><stop offset="1" stop-color="{c['glow']}" stop-opacity="0"/>
 </radialGradient>
 <linearGradient id="far" x2="0.2" y2="1">
  <stop stop-color="{c['far1']}"/><stop offset="1" stop-color="{c['far2']}"/>
 </linearGradient>
 <linearGradient id="lake" x2="0" y2="1">
  <stop stop-color="{c['lake1']}"/><stop offset="1" stop-color="{c['lake2']}"/>
 </linearGradient>
 <linearGradient id="back" x1="0.3" y1="0" x2="0.5" y2="1">
  <stop stop-color="{c['back1']}"/><stop offset="1" stop-color="{c['back2']}"/>
 </linearGradient>
 <linearGradient id="front" x1="0.5" y1="0" x2="0.7" y2="1">
  <stop stop-color="{c['front1']}"/><stop offset="0.4" stop-color="{c['front1']}"/><stop offset="1" stop-color="{c['front2']}"/>
 </linearGradient>
</defs>
<rect width="3840" height="2160" fill="url(#sky)"/>
<rect width="3840" height="2160" fill="url(#glow)"/>
<path d="M0 1370 C400 1320 780 1510 1320 1440 C1920 1360 2480 1150 2890 1190 C3280 1200 3480 1320 3840 1255 L3840 2160 H0Z" fill="url(#far)"/>
<path d="M0 1525 C1150 1530 2300 1500 3840 1515 L3840 2160 H0Z" fill="url(#lake)"/>
<path d="M0 1990 C700 1860 1360 1820 1970 1680 C2410 1580 2770 1495 3160 1435" fill="none" stroke="{c['edge']}" stroke-width="2" opacity="0.28"/>
<path d="M0 1990 C700 1860 1360 1820 1970 1680 C2410 1580 2770 1495 3160 1435 C3460 1420 3640 1530 3840 1570 L3840 2160 H0Z" fill="url(#back)"/>
<path d="M520 2160 C1360 2100 1980 1925 2470 1650 C2830 1455 3210 1270 3550 1370 C3680 1405 3770 1450 3840 1470 L3840 2160Z" fill="url(#front)"/>
<path d="M520 2160 C1360 2100 1980 1925 2470 1650 C2830 1455 3210 1270 3550 1370 C3680 1405 3770 1450 3840 1470" fill="none" stroke="{c['edge']}" stroke-width="2" opacity="0.18"/>
<image x="3440" y="110" width="160" height="160" xlink:href="data:image/png;base64,{LOGO}"/>
</svg>'''
    (DEST / f'{variant}.svg').write_text(svg)
    cairosvg.svg2png(bytestring=svg.encode(), write_to=str(DEST / f'{variant}.png'), output_width=3840, output_height=2160)

images = {}
for p in sorted(DEST.glob('*.png')):
    if p.name == 'ayusos-logo.png':
        continue
    data = p.read_bytes()
    w, h = struct.unpack('>II', data[16:24])
    assert (w, h) == (3840, 2160)
    images[p.name] = {'width': w, 'height': h, 'sha256': hashlib.sha256(data).hexdigest()}
metadata = {
    'title': 'Quietud de Jade',
    'method': 'Originales SVG dibujados mediante curvas Bézier y degradados; PNG rasterizados directamente a 3840×2160 con CairoSVG. Sin ampliar los fondos anteriores.',
    'renderer': 'CairoSVG ' + cairosvg.__version__,
    'logo': {'source': 'AyusOS-Linux/archiso/airootfs/usr/share/icons/hicolor/256x256/apps/ayusos.png', 'revision': '6d7bc2bca9853e6e12ddb8a7044e02a10aaae9a0', 'native_size': [256, 256], 'display_size_at_4k': [160, 160]},
    'images': images,
    'svg_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(DEST.glob('*.svg'))},
}
(DEST / 'provenance.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n')
print('Rendered both original vector wallpapers directly at 3840 × 2160.')
