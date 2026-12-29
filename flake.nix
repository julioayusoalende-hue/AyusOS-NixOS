{
  description = "AyusOS NixOS — perfiles KDE y Xfce";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
    home-manager = {
      url = "github:nix-community/home-manager/release-26.11";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };
  outputs = { self, nixpkgs, home-manager }:
  let
    pkgs = nixpkgs.legacyPackages.x86_64-linux;
    installed = desktop: nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [
        (./modules + "/${desktop}.nix") ./modules/maintenance.nix
        {
          system.stateVersion = "26.11";
          boot.loader.grub = { enable = true; efiSupport = true; device = "nodev"; };
          fileSystems."/boot" = { device = "/dev/disk/by-label/ESP"; fsType = "vfat"; };
          fileSystems."/" = { device = "/dev/disk/by-label/ayusos-test"; fsType = "btrfs"; };
          fileSystems."/home" = { device = "/dev/disk/by-label/ayusos-test"; fsType = "btrfs"; options = [ "subvol=@home" ]; };
          ayusos.maintenance.enable = true;
        }
      ];
    };
  in {
    nixosConfigurations = {
      ayusos-kde = nixpkgs.lib.nixosSystem {
        system = "x86_64-linux";
        modules = [ (import ./iso { desktop = "kde"; }) ];
      };
      ayusos-xfce = nixpkgs.lib.nixosSystem {
        system = "x86_64-linux";
        modules = [ (import ./iso { desktop = "xfce"; }) ];
      };
    };
    nixosModules = {
      default = self.nixosModules.kde;
      maintenance = import ./modules/maintenance.nix;
      kde = import ./modules/kde.nix;
      xfce = import ./modules/xfce.nix;
      niri = import ./modules/system.nix; # Borrador experimental, aparcado.
    };
    homeManagerModules.niri = import ./modules/home.nix;
    packages.x86_64-linux = {
      branding = import ./packages/branding.nix { pkgs = nixpkgs.legacyPackages.x86_64-linux; };
      iso-kde = self.nixosConfigurations.ayusos-kde.config.system.build.isoImage;
      iso-xfce = self.nixosConfigurations.ayusos-xfce.config.system.build.isoImage;
    };
    checks.x86_64-linux = {
      factory-tools = (import ./packages/factory-tools.nix { inherit pkgs; }).gui;
      calamares = self.nixosConfigurations.ayusos-kde.pkgs.calamares-nixos-extensions;
      installer = let python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]); in
        pkgs.runCommand "ayusos-installer-tests" { nativeBuildInputs = [ python ]; } ''
          cp -r ${self} source
          chmod -R u+w source
          export AYUSOS_UPSTREAM_BACKEND=${pkgs.calamares-nixos-extensions.src}/modules/nixos/main.py
          export AYUSOS_PCI_IDS=${pkgs.hwdata}/share/hwdata/pci.ids
          python source/tests/test_installer.py
          python source/tests/check_resources.py
          python source/tests/test_factory_reset.py
          touch $out
        '';
      installed-configs = let
        bluetoothMatches = desktop: cfg: let
          names = map nixpkgs.lib.getName cfg.environment.systemPackages;
        in cfg.hardware.bluetooth.enable
          && cfg.services.blueman.enable == (desktop == "xfce")
          && builtins.elem "blueman" names == (desktop == "xfce")
          && builtins.elem "bluedevil" names == (desktop == "kde");
        checkDesktop = desktop: let
          cfg = (installed desktop).config;
          names = map nixpkgs.lib.getName cfg.environment.systemPackages;
        in
          assert cfg.i18n.defaultLocale == "es_ES.UTF-8";
          assert self.nixosConfigurations."ayusos-${desktop}".config.i18n.defaultLocale == "es_ES.UTF-8";
          assert builtins.elem "/share/locale" cfg.environment.pathsToLink;
          assert desktop != "xfce" || builtins.elem "ayusos-sddm-translations" names;
          assert bluetoothMatches desktop cfg;
          assert bluetoothMatches desktop self.nixosConfigurations."ayusos-${desktop}".config;
          assert cfg.system.nixos.extraOSReleaseArgs.LOGO == "ayusos";
          assert !cfg.programs.kde-pim.enable;
          assert builtins.all (name: builtins.elem name names) [ "fastfetch" "btop" "htop" ];
          builtins.unsafeDiscardStringContext cfg.system.build.toplevel.drvPath;
      in pkgs.writeText "ayusos-installed-configs.json"
        (builtins.toJSON (nixpkgs.lib.genAttrs [ "kde" "xfce" ] checkDesktop));
      branding = self.packages.x86_64-linux.branding;
      xfce-theme = import ./packages/xfce-theme.nix {
        pkgs = nixpkgs.legacyPackages.x86_64-linux;
      };
    };
  };
}
