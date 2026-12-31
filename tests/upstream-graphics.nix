{ f }:
let
  lib = f.inputs.nixpkgs.lib;
  profile = desktop: graphics: lib.nixosSystem {
    system = "x86_64-linux";
    modules = [
      (../modules + "/${desktop}.nix")
      ../modules/maintenance.nix
      {
        system.stateVersion = "26.11";
        ayusos.graphics = graphics;
        ayusos.maintenance.enable = true;
        boot.loader.grub = { enable = true; efiSupport = true; device = "nodev"; };
        boot.loader.systemd-boot.enable = false;
        fileSystems."/" = { device = "/dev/disk/by-label/ayusos"; fsType = "btrfs"; };
        fileSystems."/boot" = { device = "/dev/disk/by-label/ESP"; fsType = "vfat"; };
      }
    ];
  };
  check = d: p: let cfg = (profile d p).config; in
    assert cfg.boot.loader.grub.enable && !cfg.boot.loader.systemd-boot.enable;
    assert cfg.hardware.graphics.enable;
    assert !cfg.ayusos.maintenance.autoApply;
    assert !(cfg.environment.etc ? "ayusos/testing-channel.json");
    if p == "auto" then
      assert !(builtins.elem "nvidia" cfg.services.xserver.videoDrivers);
      { inherit p; drv = builtins.unsafeDiscardStringContext cfg.system.build.toplevel.drvPath; }
    else
      assert cfg.services.xserver.videoDrivers == [ "nvidia" ];
      assert cfg.hardware.nvidia.open == (p=="nvidia-open");
      assert cfg.hardware.nvidia.modesetting.enable;
      assert cfg.specialisation ? graficos-libres;
      {
        inherit p;
        version = cfg.hardware.nvidia.package.version;
        driver = builtins.unsafeDiscardStringContext cfg.hardware.nvidia.package.drvPath;
        drv = builtins.unsafeDiscardStringContext cfg.system.build.toplevel.drvPath;
      };
in lib.genAttrs ["kde" "xfce"] (d: lib.genAttrs ["auto" "nvidia-open" "nvidia-580"] (check d))
