#!/usr/bin/env python3
"""Create a recovery-only GRUB config from the pinned unmodified ISO, QA only."""
import argparse
import re
import shlex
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
    path,sep,raw_args=kernel.partition(' ')
    if not sep or not re.fullmatch(r'/boot/[a-zA-Z0-9._+/-]+',path) or not re.fullmatch(r'/boot/[a-zA-Z0-9._+/-]+',initrd):
        raise ValueError("Expected literal ISO kernel and initrd paths")
    # Direct optical boot, not loopback, so isoboot/findiso does not apply.
    raw_args=re.sub(r'(?<!\S)\$(?:\{isoboot\}|isoboot)(?!\S)','',raw_args).strip()
    # Preserve exact literal quoting, not a reconstruction via split/join.
    # Reject GRUB control/operators/variable expansions and installed root.
    if not raw_args or not raw_args.isascii() or any(ch in raw_args for ch in '$;`|&<>\n\r{}'):
        raise ValueError('Unsafe unexpected ISO arguments: '+repr(raw_args))
    args=shlex.split(raw_args,posix=True)
    live_init=[x for x in args if re.fullmatch(r'init=/nix/store/[0-9a-df-np-sv-z]{32}-nixos-system-ayusos-live-26\.11\.20261228\.c0e0185/init',x)]
    if len(live_init)!=1 or len([x for x in args if x.startswith('init=')])!=1:
        raise ValueError('Missing genuine pinned AyusOS Live init: '+repr(args))
    # The actual original ISO uses root=fstab for its Live init. Require
    # exactly that root, not an installed init or other disk/device target.
    if [x for x in args if x.startswith('root=')]!=['root=fstab'] or any(x.startswith(('ayusos.recovery=','ayusos.resume=','resume=')) for x in args):
        raise ValueError('Installed or ambiguous recovery kernel arguments: '+repr(args))
    return ("search --file --set=root "+MARKER+"\n"
            "if [ -f ($root)"+MARKER+" ]; then\n"
            "  terminal_output console\n"
            "  if linux "+path+" "+raw_args+" ayusos.recovery=1; then\n"
            "    if initrd "+initrd+"; then\n"
            "      boot\n"
            "    fi\n"
            "  fi\n"
            "fi\n"
            "echo 'RC3 recovery boot refused'\n", path,initrd)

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
