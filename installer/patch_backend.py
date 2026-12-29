"""Apply a narrow, checked patch to the official NixOS Calamares backend."""
import ast
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()
# Keep the Calamares catalog as fallback for other languages and shared strings.
marker = '_ = gettext.translation('
assert source.count(marker) == 1
source = source.replace(marker, '_upstream = gettext.translation(')
marker = ').gettext\n'
assert source.count(marker) == 1
source = source.replace(marker, ''')
_translations = gettext.translation(
    "ayusos-installer",
    localedir="@AYUSOS_LOCALE_DIR@",
    languages=libcalamares.utils.gettext_languages(),
    fallback=True,
)
_translations.add_fallback(_upstream)
_ = _translations.gettext
''')
# Keep upstream hardware, locale, LUKS and account handling. DE is our module.
tree = ast.parse(source)
lines = source.splitlines(keepends=True)
changes = []
for node in tree.body:
    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in {'cfgplasma6', 'cfgxfce', 'cfgfirefox'} for t in node.targets):
        changes.append((node.lineno - 1, node.end_lineno, node.targets[0].id + ' = ""\n'))
assert len(changes) == 3, 'Upstream desktop templates changed: review integration.'
for start, end, replacement in sorted(changes, reverse=True):
    lines[start:end] = [replacement]
source = ''.join(lines)
# Preserve the upstream EFI variable policy and leave BIOS templates alone.
efi = '  # Use the systemd-boot EFI boot loader.\n  boot.loader.systemd-boot.enable = true;'
assert source.count(efi) == 1
source = source.replace(efi, '''  # AyusOS GRUB on the EFI system partition.
  boot.loader.grub.enable = true;
  boot.loader.grub.efiSupport = true;
  boot.loader.grub.device = "nodev";''')
old = '      ./hardware-configuration.nix'
assert source.count(old) == 1
source = source.replace(old, old + '\n      ./ayusos-profile.nix')
marker = '    # Create initial config file\n'
assert source.count(marker) == 1
source = source.replace(marker, '''    import sys
    sys.path.insert(0, "@AYUSOS_EXTENSION_MODULE_DIR@")
    from ayusos_target import prepare_target
    try:
        prepare_target(
            libcalamares.globalstorage.value("rootMountPoint"),
            libcalamares.globalstorage.value("packagechooser_packagechooser"),
            "@AYUSOS_PAYLOAD@",
        )
    except (ValueError, OSError, KeyError) as error:
        return ("No se pudo preparar AyusOS", str(error))

''' + marker)
marker = '            "--no-root-passwd",'
assert source.count(marker) == 1
source = source.replace(marker, marker + '''
            "--no-channel-copy",
            "--flake",
            root_mount_point + "/etc/nixos#ayusos",''')
ast.parse(source)
# The upstream map uses /home and /nix instead of the subvolume names in our layout.
tree = ast.parse(source)
node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'fix_btrfs_subvolumes')
lines = source.splitlines(keepends=True)
lines[node.lineno - 1:node.end_lineno] = ['def fix_btrfs_subvolumes(hardware_config, partitions):\n    from ayusos_target import fix_hardware_subvolumes\n    return fix_hardware_subvolumes(hardware_config)\n']
source = ''.join(lines)
ast.parse(source)
path.write_text(source)
