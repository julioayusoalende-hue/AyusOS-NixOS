"""Configure the upstream extension without replacing its partitioning engine."""
from pathlib import Path
import sys
import yaml
from target import BTRFS_SUBVOLUMES

root = Path(sys.argv[1])
settings = root / 'config/settings.conf'
data = yaml.safe_load(settings.read_text().replace("@out@/lib/calamares/modules", '"@out@/lib/calamares/modules"'))
data.update({
    'branding': 'ayusos', 'prompt-install': True,
    'sequence': [
        {'show': ['welcome', 'locale', 'keyboard', 'users', 'packagechooser', 'partition', 'summary']},
        {'exec': ['ayusos-preflight', 'partition', 'mount', 'nixos', 'users', 'ayusos-default-flatpaks', 'ayusos-factory', 'umount']},
        {'show': ['finished']},
    ],
})
settings.write_text(yaml.safe_dump(data, sort_keys=False))
modules = root / 'config/modules'

def write(name, data):
    (modules / (name + '.conf')).write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))

write('packagechooser', {
    'mode': 'required', 'method': 'legacy', 'labels': {'step': 'Escritorio'},
    'default': 'plasma6',
    'items': [
        {'id': 'plasma6', 'packages': ['plasma6'], 'name': 'AyusOS · KDE Plasma',
         'screenshot': 'kde.png',
         'description': 'Personaliza el panel y los widgets. Organiza tus archivos con Dolphin.'},
        {'id': 'xfce', 'packages': ['xfce'], 'name': 'AyusOS · Xfce',
         'screenshot': 'xfce.png',
         'description': 'Escritorio ligero para equipos con poca memoria. Explora tus carpetas con Thunar.'},
    ],
})
partition = yaml.safe_load((modules / 'partition.conf').read_text())
partition.update({
    'defaultFileSystemType': 'btrfs', 'availableFileSystemTypes': ['btrfs'],
    'luksGeneration': 'luks2', 'userSwapChoices': ['none'],
    'efi': {'mountPoint': '/boot', 'recommendedSize': '2GiB', 'minimumSize': '1GiB', 'label': 'EFI'},
    'partitionLayout': [{'name': 'root', 'filesystem': 'btrfs', 'noEncrypt': False,
                         'mountPoint': '/', 'size': '100%'}],
})
write('partition', partition)
mount = yaml.safe_load((modules / 'mount.conf').read_text())
mount.update({
    'btrfsSubvolumes': [{'mountPoint': mount, 'subvolume': '/' + subvol}
                        for mount, subvol in BTRFS_SUBVOLUMES.items()],
    'mountOptions': [
        {'filesystem': 'efi', 'options': ['fmask=0077', 'dmask=0077']},
        {'filesystem': 'btrfs', 'options': ['defaults', 'noatime', 'compress=zstd:1']},
    ],
})
write('mount', mount)
users = yaml.safe_load((modules / 'users.conf').read_text())
users.update({'allowWeakPasswords': False, 'doAutologin': False})
write('users', users)
welcome = yaml.safe_load((modules / 'welcome.conf').read_text())
welcome['requirements'].update({'requiredStorage': 40, 'requiredRam': 3.0})
write('welcome', welcome)
