"""LAB ONLY: compare selected native effective NixOS configuration.

Hash inside the evaluator, so locally configured user/boot data is not printed.
No secret contents are evaluated, copied or returned. A future adapter must
call only pinned Nix on already authenticated source in a locked transaction.
"""
import json
from pathlib import Path
import re
import subprocess
import stable_policy as P
import project_migration as PM

# Note: user options may contain private password fields; only these selected
# account properties are consulted, and only the digest leaves Nix.
PROJECTION = r'''c:
let
  user = u: {
    inherit (u) uid group extraGroups home createHome isNormalUser isSystemUser;
    shell = if u.shell == null then null else toString u.shell;
  };
  fs = f: { inherit (f) device fsType options neededForBoot; };
  luks = dev: { inherit (dev) device allowDiscards; };
  printer = c.services.printing;
  avahi = c.services.avahi;
  fw = c.networking.firewall;
  checks = {
    identity = { inherit (c.system) stateVersion; release = c.system.nixos.release;
                 distro = c.system.nixos.distroId; name = c.system.nixos.distroName; };
    desktop = { kde = c.services.desktopManager.plasma6.enable;
                xfce = c.services.xserver.desktopManager.xfce.enable;
                session = c.services.displayManager.defaultSession; };
    users = builtins.mapAttrs (_: user) c.users.users;
    filesystems = builtins.mapAttrs (_: fs) c.fileSystems;
    luks = builtins.mapAttrs (_: luks) c.boot.initrd.luks.devices;
    boot = { grub = c.boot.loader.grub.enable; efi = c.boot.loader.grub.efiSupport;
             efiMount = c.boot.loader.efi.efiSysMountPoint;
             inherit (c.boot.loader.grub) devices; timeout = c.boot.loader.timeout; };
    locales = { inherit (c.i18n) defaultLocale; zone = c.time.timeZone; };
    network = { inherit (c.networking) hostName enableIPv6;
                nm = c.networking.networkmanager.enable; };
    firewall = { inherit (fw) enable backend allowedTCPPorts allowedUDPPorts
                  allowedTCPPortRanges allowedUDPPortRanges extraCommands extraInputRules; };
    printing = { inherit (printer) enable listenAddresses allowFrom defaultShared browsing openFirewall;
                 browsed = printer.browsed.enable; };
    discovery = { inherit (avahi) enable nssmdns4 nssmdns6 openFirewall wideArea settings; };
    security = { polkit = c.security.polkit.enable; pkexec = c.security.polkit.enablePkexecWrapper;
                 scanner = c.hardware.sane.openFirewall; saned = c.services.saned.enable; };
  };
in builtins.mapAttrs (_: value: builtins.hashString "sha256" (builtins.toJSON value)) checks'''
FIELDS={"identity","desktop","users","filesystems","luks","boot","locales","network",
        "firewall","printing","discovery","security"}

def evaluate(source, *, run=subprocess.run):
    source=Path(source)
    PM.check(source.resolve(strict=True)==source and source.is_dir(),"unsafe evaluation directory")
    flake="path:"+str(source)+"#nixosConfigurations.ayusos.config"
    # --no-write-lock-file also refuses to persist changes to input locks.
    # cwd inside existing canonical root; no profile or boot actions.
    try:
        r=run(["nix","eval","--json","--no-write-lock-file",flake,"--apply",PROJECTION],
              cwd=source,check=True,capture_output=True,timeout=300)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired,OSError):
        raise ValueError("native effective configuration evaluation refused") from None
    # Do NOT forward evaluator stderr into logs: Nix errors can include
    # machine-specific values. In native code wrap CalledProcessError.
    PM.check(0<len(r.stdout)<=16384,"effective proof size")
    result=P.load(r.stdout)
    PM.check(isinstance(result,dict) and set(result)==FIELDS and all(type(v) is str and
             re.fullmatch(r"[a-f0-9]{64}",v) for v in result.values()),"effective proof schema")
    return result

def compare(original,stage):
    old=evaluate(original);new=evaluate(stage)
    changed=sorted(k for k in FIELDS if old[k]!=new[k])
    PM.check(not changed,"effective configuration changed: "+", ".join(changed))
    return {"projectionSha256":PM.sha(PROJECTION.encode()),"effective":old}
