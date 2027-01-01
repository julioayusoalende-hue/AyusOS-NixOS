"""Invoke only the genuine installed preflight on BIOS Live.
Never launches Calamares, touches partition jobs, or supplies a disk plan.
"""
import json,os,re,runpy,subprocess,sys,types
from pathlib import Path
assert os.geteuid()==0
assert subprocess.check_output(['systemd-detect-virt'],text=True).strip() in ('kvm','qemu')
assert Path('/etc/ayusos/live').exists() and not Path('/sys/firmware/efi').is_dir()
edition=sys.argv[1]
assert edition in ('kde','xfce')
for dev,role in [('vda','main'),('vdb','bak')]:
    assert Path('/dev/disk/by-id/virtio-ayusos-rc3-'+edition+'-'+role).resolve(strict=True)==Path('/dev/'+dev)
    assert not list(Path('/sys/class/block/'+dev).glob(dev+'[0-9]*'))
assert 'ro' in subprocess.check_output(['findmnt','-no','OPTIONS','/mnt/guest'],text=True).strip().split(',')
paths=subprocess.check_output(['nix-store','-qR','/run/current-system'],text=True).splitlines()
modules=[Path(p)/'lib/calamares/modules/ayusos-preflight/main.py' for p in paths]
modules=[p for p in modules if p.is_file()]
# system-path exposes the package through a symlink; resolve both names.
# Require precisely one immutable package module, not merely two equal names.
def unique_module(candidates):
    resolved={p.resolve(strict=True) for p in candidates}
    assert len(resolved)==1, (candidates, resolved)
    return next(iter(resolved))
module=unique_module(modules)
assert module.is_file() and Path('/nix/store') in module.parents
template=Path('/mnt/guest/bios-preflight-source.py').read_bytes()
raw=module.read_bytes()
# Store install substitutes only @AYUSOS_PAYLOAD@ (packages/calamares.nix).
assert template.count(b'@AYUSOS_PAYLOAD@')==1
payload=re.search(rb"payload = Path\('(/nix/store/[0-9a-df-np-sv-z]{32}-[^'\n]+)'\)",raw)
assert payload and raw==template.replace(b'@AYUSOS_PAYLOAD@',payload.group(1)), 'installed preflight differs from exact audited source'
# No storage object or filesystem plan is supplied. The actual code checks
# real firmware before touching libcalamares globalstorage; any use fails.
class Forbidden:
    def __getattribute__(self,name):raise AssertionError('preflight attempted Calamares globalstorage: '+name)
mock=types.ModuleType('libcalamares');mock.globalstorage=Forbidden();sys.modules['libcalamares']=mock
ns=runpy.run_path(str(module))
result=ns['run']()
assert result==('Arranca el USB en modo UEFI','Esta primera edición requiere UEFI. Reinicia y elige la entrada UEFI del USB.')
print('NATIVE_BIOS_ACTUAL_INSTALLED_PREFLIGHT_REFUSAL_WITHOUT_PARTITION',json.dumps(result,ensure_ascii=False))
