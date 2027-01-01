let
  f = builtins.getFlake ("path:" + toString ./fixture-root/etc/nixos);
  sys = f.nixosConfigurations.ayusos;
  pkgs = sys.pkgs;
  # Same pinned Nixpkgs, native bootable disk, no installer rebuild.
  image = import (f.inputs.nixpkgs.outPath + "/nixos/lib/make-disk-image.nix") {
    inherit pkgs;
    inherit (sys) config;
    inherit (pkgs) lib;
    format = "qcow2";
    partitionTableType = "legacy";
    label = "rc4lab";
    fsType = "ext4";
    diskSize = "auto";
    additionalSpace = "8G";
    copyChannel = false;
    installBootLoader = true;
    contents = [ {
      source = f.outPath;
      target = "/etc/nixos";
      mode = "u+rwX,go-w";
      user = "root";
      group = "root";
    } ];
  };
in {
  inherit image;
  imageDrv = image.drvPath;
  oldGenerationDrv = sys.config.system.build.toplevel.drvPath;
  channel = builtins.fromJSON (builtins.readFile (f.outPath + "/ayusos/config/testing-channel.json"));
  bootLoader = sys.config.boot.loader.grub.enable;
  pin = f.inputs.nixpkgs.rev;
  rootFs = sys.config.fileSystems."/".fsType;
}
