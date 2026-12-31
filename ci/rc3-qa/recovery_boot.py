#!/usr/bin/env python3
"""Create a recovery-only GRUB config from the pinned unmodified ISO, QA only."""
import argparse
import re
import subprocess as sp
from pathlib import Path

MARKER = "/EFI/nixos-installer-image"
CFG = "/EFI/BOOT/grub.cfg"

def recovery_config(original):
    # Pinned nixpkgs c0e0185 iso-image.nix renders this first installer
    # menuentry; other entries can repeat the title in submenus. Do not
    # evaluate arbitrary GRUB input or load an installed root.
    pattern = r"(?m)^\s*menuentry '([^'\n]*Iniciar AyusOS[^'\n]*)' --class installer \{\s*\n(.*?)^\s*\}\s*$"
    matches = list(re.finditer(pattern, original, re.S|re.M))
    if not matches:
        raise ValueError("Missing exact ISO installer menu")
    body=matches[0].group(2)
    lines=[x.strip() for x in body.splitlines() if x.strip() and not x.strip().startswith('#')]
    if len(lines)!=3 or lines[0]!='terminal_output console':
        raise ValueError("Unexpected default ISO stanza")
    kernel=lines[1].removeprefix('linux ')
    initrd=lines[2].removeprefix('initrd ')
    if not lines[1].startswith('linux ') or not lines[2].startswith('initrd '):
        raise ValueError("Unexpected kernel/initrd commands")
    parts=kernel.split()
    if not parts or not re.fullmatch(r'/boot/[a-zA-Z0-9._+/-]+',parts[0]) or not re.fullmatch(r'/boot/[a-zA-Z0-9._+/-]+',initrd):
        raise ValueError("Expected literal ISO kernel and initrd paths")
    # Direct optical boot, not loopback, so isoboot/findiso does not apply.
    args=[x for x in parts[1:] if x!='${isoboot}']
    if not any(re.fullmatch(r'init=/nix/store/[A-Za-z0-9._+-]+/init',x) for x in args):
        raise ValueError("Missing exact store init")
    if any(not re.fullmatch(r'[A-Za-z0-9_./=,:+-]+',x) or x.startswith(('root=fstab','ayusos.recovery=','ayusos.resume=')) for x in args):
        raise ValueError("Ambiguous or installed kernel arguments")
    return ("search --file --set=root "+MARKER+"\n"
            "if [ -f ($root)"+MARKER+" ]; then\n"
            "  terminal_output console\n"
            "  if linux "+" ".join([parts[0]]+args)+" ayusos.recovery=1; then\n"
            "    if initrd "+initrd+"; then\n"
            "      boot\n"
            "    fi\n"
            "  fi\n"
            "fi\n"
            "echo 'RC3 recovery boot refused'\n", parts[0],initrd)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('iso',type=Path);parser.add_argument('tools',type=Path)
    a=parser.parse_args()
    iso=a.iso.resolve(strict=True); root=a.tools.resolve(strict=True)
    cfg=root/'original-grub.cfg'
    dest=root/'rc3-recovery.cfg'
    if cfg.exists() or dest.exists():raise FileExistsError('Refuse overwriting tools')
    sp.run(['xorriso','-osirrox','on','-indev',str(iso),'-extract',CFG,str(cfg)],check=True)
    data,kernel,initrd=recovery_config(cfg.read_text())
    for path in (MARKER,kernel,initrd):
        sp.run(['xorriso','-indev',str(iso),'-ls',path],check=True,capture_output=True,text=True)
    dest.write_text(data)
    cfg.unlink()
    print('RC3_EXACT_ISO_RECOVERY_CONFIG_GENERATED',kernel,initrd)
if __name__=='__main__':main()
