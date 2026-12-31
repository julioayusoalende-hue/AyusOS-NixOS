{ f, old }:
let
  newPkgs=f.inputs.nixpkgs.legacyPackages.x86_64-linux;
  oldPkgs=old.inputs.nixpkgs.legacyPackages.x86_64-linux;
  common = source: pin: { pkgs, lib, ... }: {
    assertions = [{ assertion = toString pkgs.path == toString pin.outPath; message = "actual selected Nixpkgs source path differs from exact locked input"; }];
    environment.etc."ayusos-lab-upstream".text = pin.rev + "\n" + toString pkgs.path + "\n";
    imports = [ (source + "/modules/boot-branding.nix") (source + "/modules/maintenance.nix") ];
    system.stateVersion="26.11";
    users.users.compat = { isNormalUser=true; uid=1000; initialPassword="isolated-lab-only"; };
    ayusos.maintenance.enable=true;
    boot.loader.grub.enable=true;
    boot.loader.grub.efiSupport=true;
    boot.loader.grub.efiInstallAsRemovable=true;
    boot.loader.efi.canTouchEfiVariables=false;
    boot.loader.systemd-boot.enable=false;
    systemd.services.ayusos-flathub.enable=false;
    systemd.timers.ayusos-bazaar.enable=false;
    systemd.timers.ayusos-default-flatpaks.enable=false;
    systemd.timers.ayusos-update.enable=false;
    systemd.timers.ayusos-cleanup.enable=false;
    virtualisation = { memorySize=1536;cores=2;graphics=false;useBootLoader=true;useEFIBoot=true;diskSize=10000; };
    environment.systemPackages=[pkgs.python3 pkgs.openssl pkgs.xdg-utils];
  };
  newEval = f.inputs.nixpkgs.lib.nixos.evalTest {
    name="ayusos-upstream-lean-uefi-migration";
    hostPkgs=newPkgs;
    node.pkgsReadOnly=false;
    nodes.machine=common f.outPath f.inputs.nixpkgs;
    testScript="";
  };
  newSystem=newEval.config.nodes.machine.system.build.toplevel;
  oldLock=old.outPath + "/flake.lock";
  newLock=f.outPath + "/flake.lock";
  # Product update verifier with disposable in-guest RSA key and synthetic
  # evidence explicitly not a release authorization. No network or real key.
  signedFixture=oldPkgs.writeText "synthetic-rc3-verification.py" ''
    import datetime, hashlib, importlib.util, json, pathlib, subprocess
    from tempfile import TemporaryDirectory
    spec=importlib.util.spec_from_file_location("update_system","${old.outPath}/scripts/update_system.py")
    u=importlib.util.module_from_spec(spec); spec.loader.exec_module(u)
    old=json.load(open("${oldLock}"))["nodes"]["nixpkgs"]["locked"]
    new=json.load(open("${newLock}"))["nodes"]["nixpkgs"]["locked"]
    assert old["rev"]=="c0e0185d28c3e3e945c9a937dc59cc1f7ea5c684" and new["rev"]=="02a9f7a576edafdffba565cbfd9fabf5996e88f6"
    now=datetime.datetime.now(datetime.timezone.utc)
    stamp=lambda x:x.strftime("%Y-%m-%dT%H:%M:%SZ")
    images={}
    for d in ("kde","xfce"):
        h=hashlib.sha256(("SYNTHETIC_LAB_NOT_ISO_"+d).encode()).hexdigest()
        tags=u.BASE_TESTS+u.RC2_TESTS+u.RC3_TESTS+(u.RC2_KDE_TESTS if d=="kde" else u.RC3_XFCE_TESTS)
        images[d]={"sha256":h,"tests":{t:{"sha256":h,"pass":True,"evidence":hashlib.sha256(("synthetic:"+t).encode()).hexdigest()} for t in tags}}
    catalog=hashlib.sha256(b"[]\n").hexdigest()
    release={"channel":u.CURRENT_CHANNEL,"approved":True,"commit":"460572cd64a0c8b2653314232c30a8337c94b8b8","sequence":2,"issuedAt":stamp(now-datetime.timedelta(minutes=1)),"expiresAt":stamp(now+datetime.timedelta(hours=1)),"previous":old["rev"],"nixpkgs":new,"managed":{"packages":[],"sha256":catalog,"previousSha256":catalog},"images":images}
    with TemporaryDirectory() as td:
        p=pathlib.Path(td)
        subprocess.run(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048","-out",str(p/"key")],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        subprocess.run(["openssl","pkey","-in",str(p/"key"),"-pubout","-out",str(p/"pub")],check=True)
        raw=json.dumps(release).encode()
        (p/"manifest").write_bytes(raw)
        subprocess.run(["openssl","dgst","-sha256","-sign",str(p/"key"),"-out",str(p/"signature"),str(p/"manifest")],check=True)
        assert u.verify_release(raw,p/"signature",p/"pub",expected_channel=u.CURRENT_CHANNEL)["nixpkgs"]==new
        try: u.verify_release(raw+b" ",p/"signature",p/"pub",expected_channel=u.CURRENT_CHANNEL)
        except subprocess.CalledProcessError: pass
        else: raise AssertionError("altered manifest accepted")
    print("SYNTHETIC_SIGNATURE_BINDING_EXACT_UPSTREAM_PASS")
  '';
in oldPkgs.testers.runNixOSTest {
  name="ayusos-upstream-lean-uefi-migration";
  globalTimeout=600;
  node.pkgsReadOnly=false;
  nodes.machine = { ... }: {
    imports=[(common old.outPath old.inputs.nixpkgs)];
    system.extraDependencies=[newSystem signedFixture oldLock newLock];
  };
  testScript = ''
    machine.start()
    def boot_ready():
        machine.wait_for_unit("multi-user.target")
        machine.succeed("test -d /sys/firmware/efi && test -s /boot/grub/grub.cfg && test -s /boot/EFI/BOOT/BOOTX64.EFI")
    boot_ready()
    machine.succeed("nixos-version --json | tee /tmp/version.json && grep -Fx c0e0185d28c3e3e945c9a937dc59cc1f7ea5c684 /etc/ayusos-lab-upstream && grep -Fx "+ "${old.inputs.nixpkgs.outPath}" +" /etc/ayusos-lab-upstream && python3 -c 'import json; x=json.load(open(\"/tmp/version.json\")); assert x[\"nixpkgsRevision\"]==\"constant-nixos-revision\" and x[\"nixosVersion\"]==\"26.11test\"'")
    machine.succeed("test -s /boot/grub/grub.cfg && test -d /sys/firmware/efi")
    machine.succeed("python3 ${signedFixture}")
    machine.succeed("install -m 600 -o compat -g users /dev/null /home/compat/preserved && printf 'preserve exact user data\\n' > /home/compat/preserved")
    old_path=machine.succeed("readlink -f /run/booted-system").strip()
    profile=machine.succeed("readlink -f /nix/var/nix/profiles/system").strip()
    assert old_path==profile,(old_path,profile)
    machine.succeed("sha256sum /home/compat/preserved > /root/preserved.sha256")
    target="${newSystem}"
    assert old_path!=target
    machine.succeed("nix-env -p /nix/var/nix/profiles/system --set "+target)
    machine.succeed(target+"/bin/switch-to-configuration boot")
    machine.succeed("grep -F "+target+" /boot/grub/grub.cfg")
    machine.succeed("test $(readlink -f /run/booted-system) = "+old_path)
    print("REAL_NEW_GRUB_GENERATION_STAGED_WITHOUT_LIVE_SWITCH_PASS")
    machine.reboot()
    boot_ready()
    machine.succeed("test $(readlink -f /run/booted-system) = "+target)
    machine.succeed("nixos-version --json | tee /tmp/version.json && grep -Fx 02a9f7a576edafdffba565cbfd9fabf5996e88f6 /etc/ayusos-lab-upstream && grep -Fx "+ "${f.inputs.nixpkgs.outPath}" +" /etc/ayusos-lab-upstream && python3 -c 'import json; x=json.load(open(\"/tmp/version.json\")); assert x[\"nixpkgsRevision\"]==\"constant-nixos-revision\" and x[\"nixosVersion\"]==\"26.11test\"'")
    machine.succeed("sha256sum -c /root/preserved.sha256")
    machine.succeed("test -x /run/current-system/sw/bin/ayusos-update-notifications && test -f /run/current-system/sw/share/applications/ayusos-update-status.desktop && test -x /run/current-system/sw/bin/ayusos-backup && test ! -e /etc/ayusos/testing-channel.json")
    print("REAL_SIGNED_SYNTHETIC_PIN_NEW_GENERATION_BOOT_AND_MAINTENANCE_PASS")
    machine.succeed("nix-env -p /nix/var/nix/profiles/system --rollback")
    machine.succeed("test $(readlink -f /nix/var/nix/profiles/system) = "+old_path)
    machine.succeed(old_path+"/bin/switch-to-configuration boot")
    machine.reboot()
    boot_ready()
    machine.succeed("test $(readlink -f /run/booted-system) = "+old_path)
    machine.succeed("nixos-version --json | tee /tmp/version.json && grep -Fx c0e0185d28c3e3e945c9a937dc59cc1f7ea5c684 /etc/ayusos-lab-upstream && grep -Fx "+ "${old.inputs.nixpkgs.outPath}" +" /etc/ayusos-lab-upstream && python3 -c 'import json; x=json.load(open(\"/tmp/version.json\")); assert x[\"nixpkgsRevision\"]==\"constant-nixos-revision\" and x[\"nixosVersion\"]==\"26.11test\"'")
    machine.succeed("sha256sum -c /root/preserved.sha256")
    print("REAL_GRUB_ROLLBACK_OLD_GENERATION_AND_DATA_PASS")
  '';
}
