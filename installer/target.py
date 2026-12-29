"""Pure target preparation helpers used by the NixOS Calamares backend.

No partitioning, password handling or shell interpolation happens here.
"""
from pathlib import Path
import json
import shutil
import re

BTRFS_SUBVOLUMES = {'/': '@', '/home': '@home', '/nix': '@nix',
                    '/var/log': '@log', '/var/cache': '@cache',
                    '/var/lib/ayusos/factory': '@factory'}


def fix_hardware_subvolumes(hardware_config):
    """Correct only Btrfs options; preserve devices, UUIDs and other filesystems."""
    pattern = r'(fileSystems\."([^\"]+)"\s*=\s*\{)(.*?)(\n\s*\};)'
    def replace(match):
        start, mount, body, end = match.groups()
        if mount not in BTRFS_SUBVOLUMES or not re.search(r'fsType\s*=\s*"btrfs"', body):
            return match.group(0)
        wanted = 'subvol=' + BTRFS_SUBVOLUMES[mount]
        if re.search(r'"subvol=[^\"]*"', body):
            body = re.sub(r'"subvol=[^\"]*"', lambda _: '"' + wanted + '"', body)
        else:
            # Missing options are possible on the top-level root subvolume.
            options = re.search(r'options\s*=\s*\[', body)
            if options:
                body = body[:options.end()] + ' "' + wanted + '" ' + body[options.end():]
            else:
                body += '\n      options = [ "' + wanted + '" ];'
        return start + body + end
    return re.sub(pattern, replace, hardware_config, flags=re.DOTALL)


DESKTOPS = {'plasma6': 'kde', 'xfce': 'xfce'}


def _nvidia_chips(database):
    """Use only the NVIDIA device records, never subsystem or marketing names."""
    active = False
    chips = {}
    with database.open(encoding='utf-8', errors='replace') as stream:
        for line in stream:
            if re.match(r'^[0-9a-f]{4} ', line):
                if active:
                    break
                active = line.startswith('10de ')
            elif active:
                match = re.match(r'^\t([0-9a-f]{4})\s+([A-Z]{2})\d{3}', line)
                if match:
                    chips[match[1]] = match[2]
    return chips


def _bus_id(device):
    domain, bus, slot, function = (int(part, 16) for part in re.split('[:.]', device.name))
    return f'PCI:{bus}' + (f'@{domain}' if domain else '') + f':{slot}:{function}'


def graphics_config(devices=Path('/sys/bus/pci/devices'), database=Path('@AYUSOS_PCI_IDS@')):
    """Generate only fixed Nix literals and numeric bus addresses."""
    try:
        gpus = []
        others = []
        for device in devices.iterdir():
            if int((device / 'class').read_text(), 16) >> 16 != 3:
                continue
            vendor = int((device / 'vendor').read_text(), 16)
            if vendor == 0x10de:
                gpus.append(device)
            else:
                others.append((vendor, device))
        if not gpus:
            return ''
        chips = _nvidia_chips(database)
        families = {chips.get(f"{int((gpu / 'device').read_text(), 16):04x}") for gpu in gpus}
        if families <= {'TU', 'GA', 'AD', 'GH', 'GB'}:
            profile = 'nvidia-open'
        elif families <= {'GM', 'GP', 'GV'}:
            profile = 'nvidia-580'
        else:
            return ''
        settings = f'  ayusos.graphics = "{profile}";\n'
        if others:
            if len(others) != 1 or len(gpus) != 1:
                return ''
            vendor, primary = others[0]
            key = {0x8086: 'intel', 0x1002: 'amdgpu'}.get(vendor)
            if not key or (primary / 'boot_vga').read_text().strip() != '1':
                return ''
            settings += f'''  hardware.nvidia.prime = lib.mkIf (config.ayusos.graphics != "auto") {{
    offload.enable = true;
    offload.enableOffloadCmd = true;
    nvidiaBusId = "{_bus_id(gpus[0])}";
    {key}BusId = "{_bus_id(primary)}";
  }};
'''
        return settings
    except (OSError, ValueError):
        return ''


def prepare_target(root, desktop, payload, version='26.11'):
    if desktop not in DESKTOPS:
        raise ValueError('Selecciona KDE Plasma o Xfce.')
    root = Path(root).resolve()
    payload = Path(payload)
    if root == Path('/') or not root.is_dir():
        raise ValueError('El destino debe ser el sistema montado, nunca el equipo live.')
    # Calamares owns this new installation tree. Refuse an incomplete payload.
    lock = json.loads((payload / 'flake.lock').read_text())
    if 'nixpkgs' not in lock['nodes']:
        raise ValueError('Falta la revisión fijada de Nixpkgs.')
    config = root / 'etc/nixos'
    config.mkdir(parents=True, exist_ok=True)
    shutil.copytree(payload, config / 'ayusos', dirs_exist_ok=True)
    (config / 'ayusos-profile.nix').write_text('''{ config, lib, ... }: {
  imports = [
    ./ayusos/modules/%s.nix
    ./ayusos/modules/maintenance.nix
  ];
  ayusos.maintenance.enable = true;
%s}
''' % (DESKTOPS[desktop], graphics_config()))
    (config / 'flake.nix').write_text('''{
  description = "Configuración declarativa de AyusOS";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-%s";
  outputs = { nixpkgs, ... }: {
    nixosConfigurations.ayusos = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [ ./configuration.nix ];
    };
  };
}
''' % version)
    # Drop unused Home Manager input from the project lock, without refetching.
    locked = {'nodes': {'root': {'inputs': {'nixpkgs': 'nixpkgs'}},
                        'nixpkgs': lock['nodes']['nixpkgs']},
              'root': 'root', 'version': 7}
    (config / 'flake.lock').write_text(json.dumps(locked, indent=2) + '\n')
