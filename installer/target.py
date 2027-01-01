"""Pure target preparation helpers used by the NixOS Calamares backend.

No partitioning, password handling or shell interpolation happens here.
"""
from pathlib import Path
import json
import shutil
import re
import os
import stat
import hashlib
import tempfile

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


def _secure_dir(path, owner):
    info=path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=owner or info.st_mode&0o022 or path.resolve(strict=True)!=path:
        raise ValueError('Directorio de instalación inseguro.')


def _sync_dir(path):
    fd=os.open(path,os.O_DIRECTORY|os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)


def _file_digest(path):
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):
            digest.update(chunk)
    return digest.hexdigest()


def _payload_inventory(root, owner, *, normalize):
    _secure_dir(root,owner)
    inventory={}
    for path in sorted(root.rglob('*')):
        rel=path.relative_to(root).as_posix()
        info=path.lstat()
        if info.st_uid!=owner:raise ValueError('Fichero de instalación ajeno.')
        if stat.S_ISLNK(info.st_mode):
            # Nix source contains relative aliases for artwork. Materialize
            # only leaf links inside the trusted payload, never outside it.
            target=path.resolve(strict=True)
            if not normalize or path.readlink().is_absolute() or root not in target.parents or not target.is_file():
                raise ValueError('Enlace de instalación externo o no regular.')
            info=target.stat()
            if info.st_uid!=owner:raise ValueError('Destino de enlace ajeno.')
        elif info.st_mode&0o022:
            raise ValueError('Fichero de instalación modificable por terceros.')
        if stat.S_ISDIR(info.st_mode):
            if path.is_symlink():raise ValueError('Enlace a directorio no admitido.')
            inventory[rel]=('dir',0o755 if normalize else stat.S_IMODE(info.st_mode))
        elif stat.S_ISREG(info.st_mode):
            if info.st_mode&0o022:raise ValueError('Fichero de instalación modificable por terceros.')
            mode=(0o755 if info.st_mode&0o111 else 0o644) if normalize else stat.S_IMODE(info.st_mode)
            inventory[rel]=('file',mode,_file_digest(path))
        else:
            raise ValueError('Ruta especial en el payload de instalación.')
    return inventory


def copy_managed_payload(payload, destination):
    """Normalize only newly copied, trusted managed source; never chmod a user tree."""
    payload=Path(payload).resolve(strict=True);destination=Path(destination)
    owner=os.geteuid()
    _secure_dir(destination.parent,owner)
    if payload==destination or payload in destination.parents or destination in payload.parents:
        raise ValueError('Origen y destino de instalación superpuestos.')
    wanted=_payload_inventory(payload,owner,normalize=True)
    if destination.exists() or destination.is_symlink():
        # A retry may reuse the identical previous staged installation. Never
        # overwrite or chmod a customized/pre-existing source.
        if destination.is_symlink() or stat.S_IMODE(destination.lstat().st_mode)!=0o755 or _payload_inventory(destination,owner,normalize=False)!=wanted:
            raise ValueError('Configuración AyusOS existente y no idéntica.')
        return
    with tempfile.TemporaryDirectory(prefix='.ayusos-copy-',dir=destination.parent) as tmp:
        stage=Path(tmp)/'payload';stage.mkdir(mode=0o755);stage.chmod(0o755)
        for rel,row in wanted.items():
            dest=stage/rel
            if row[0]=='dir':
                dest.mkdir(mode=0o755);dest.chmod(0o755)
            else:
                # The inventory validated any leaf symlink. Directories
                # were created by us inside the private temporary root.
                src=payload/rel
                fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,row[1])
                with os.fdopen(fd,'wb') as stream,src.open('rb') as source:
                    shutil.copyfileobj(source,stream)
                    os.fchmod(stream.fileno(),row[1])
                    stream.flush();os.fsync(stream.fileno())
        if _payload_inventory(payload,owner,normalize=True)!=wanted or _payload_inventory(stage,owner,normalize=False)!=wanted:
            raise ValueError('Copia de instalación no coincide.')
        for rel,row in reversed(list(wanted.items())):
            if row[0]=='dir':_sync_dir(stage/rel)
        _sync_dir(stage)
        if destination.exists() or destination.is_symlink():raise ValueError('Destino de instalación apareció durante copia.')
        stage.rename(destination);_sync_dir(destination.parent)


def _write_generated(path, text):
    owner=os.geteuid()
    _secure_dir(path.parent,owner)
    if path.exists() or path.is_symlink():
        info=path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=owner or info.st_mode&0o022:
            raise ValueError('Configuración generada existente insegura.')
    fd,tmp=tempfile.mkstemp(prefix='.ayusos-generated-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as stream:
            stream.write(text);stream.flush();os.fchmod(stream.fileno(),0o644);os.fsync(stream.fileno())
        os.replace(tmp,path);_sync_dir(path.parent)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def prepare_target(root, desktop, payload, version='26.11'):
    if desktop not in DESKTOPS:
        raise ValueError('Selecciona KDE Plasma o Xfce.')
    root = Path(root).resolve()
    payload = Path(payload).resolve(strict=True)
    if root == Path('/') or not root.is_dir():
        raise ValueError('El destino debe ser el sistema montado, nunca el equipo live.')
    # Calamares owns this new installation tree. Refuse an incomplete payload.
    owner=os.geteuid()
    _secure_dir(root,owner);_secure_dir(payload,owner)
    lock_path=payload/'flake.lock';info=lock_path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=owner or info.st_mode&0o022 or info.st_size>1024*1024:
        raise ValueError('Revisión de instalación no segura.')
    lock = json.loads(lock_path.read_text())
    if 'nixpkgs' not in lock['nodes']:
        raise ValueError('Falta la revisión fijada de Nixpkgs.')
    config = root / 'etc/nixos'
    for directory in (root/'etc',config):
        directory.mkdir(mode=0o755,exist_ok=True)
        _secure_dir(directory,owner)
    settings=graphics_config()
    profile_template='''{ config, lib, ... }: {
  imports = [
    ./ayusos/modules/%s.nix
    ./ayusos/modules/maintenance.nix
  ];
  ayusos.maintenance.enable = true;
%s}
'''
    profiles={profile_template%(name,settings) for name in DESKTOPS.values()}
    profile=profile_template%(DESKTOPS[desktop],settings)
    flake='''{
  description = "Configuración declarativa de AyusOS";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-%s";
  outputs = { nixpkgs, ... }: {
    nixosConfigurations.ayusos = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [ ./configuration.nix ];
    };
  };
}
''' % version
    # Drop unused Home Manager input from the project lock, without refetching.
    locked = {'nodes': {'root': {'inputs': {'nixpkgs': 'nixpkgs'}},
                        'nixpkgs': lock['nodes']['nixpkgs']},
              'root': 'root', 'version': 7}
    lock_text=json.dumps(locked,indent=2)+'\n'
    # Existing generated files may be exact outputs of a previous installer
    # retry only. Never replace a custom installed profile or lock.
    for name,accepted in (('ayusos-profile.nix',profiles),('flake.nix',{flake}),('flake.lock',{lock_text})):
        path=config/name
        if path.exists() or path.is_symlink():
            info=path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=owner or info.st_mode&0o022 or path.read_text() not in accepted:
                raise ValueError('Configuración existente distinta de la instalación preparada.')
    copy_managed_payload(payload,config/'ayusos')
    _write_generated(config/'ayusos-profile.nix',profile)
    _write_generated(config/'flake.nix',flake)
    _write_generated(config/'flake.lock',lock_text)
