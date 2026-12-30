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
      store = import ./packages/store { inherit pkgs; };
      branding = import ./packages/branding.nix { pkgs = nixpkgs.legacyPackages.x86_64-linux; };
      iso-kde = self.nixosConfigurations.ayusos-kde.config.system.build.isoImage;
      iso-xfce = self.nixosConfigurations.ayusos-xfce.config.system.build.isoImage;
      # Real notification transport test runs under a fresh, private D-Bus
      # outside the package builder's sandbox, never on a user's session bus.
      notification-dbus-test = let
        python = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
      in pkgs.writeShellApplication {
        name = "ayusos-notification-dbus-test";
        runtimeInputs = [ pkgs.dbus pkgs.coreutils ];
        text = ''
          work=$(mktemp -d)
          config="$work/session.conf"
          trap 'rm -f -- "$config"; rmdir -- "$work" 2>/dev/null || true' EXIT
          export XDG_RUNTIME_DIR="$work"
          export GI_TYPELIB_PATH="${nixpkgs.lib.makeSearchPath "lib/girepository-1.0" [ pkgs.glib.out pkgs.gobject-introspection ]}"
          export AYUSOS_TEST_ISOLATED_DBUS=1
          socket="ayusos-notification-test-$(basename -- "$work")-$$"
          cat > "$config" <<CONF
<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN" "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:abstract=$socket</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <deny user="*"/><allow user="$(id -u)"/>
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/><allow own="*"/>
  </policy>
</busconfig>
CONF
          dbus-run-session --dbus-daemon=${pkgs.dbus}/bin/dbus-daemon --config-file="$config" -- ${python}/bin/python3 ${self}/tests/test_update_notification_dbus.py
        '';
      };
    };
    checks.x86_64-linux = {
      factory-tools = (import ./packages/factory-tools.nix { inherit pkgs; }).gui;
      calamares = self.nixosConfigurations.ayusos-kde.pkgs.calamares-nixos-extensions;
      installer = let python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]); in
        pkgs.runCommand "ayusos-installer-tests" { nativeBuildInputs = [ python pkgs.openssl pkgs.kdePackages.kconfig pkgs.restic pkgs.util-linux ]; } ''
          cp -r ${self} source
          chmod -R u+w source
          export AYUSOS_UPSTREAM_BACKEND=${pkgs.calamares-nixos-extensions.src}/modules/nixos/main.py
          export AYUSOS_PCI_IDS=${pkgs.hwdata}/share/hwdata/pci.ids
          python source/tests/test_installer.py
          python source/tests/test_bazaar.py
          python source/tests/check_resources.py
          python source/tests/test_kde_animations.py
          python source/tests/test_plasma_panel.py
          python source/tests/test_xfce_panel.py
          AYUSOS_REQUIRE_NATIVE_KCONFIG=1 python source/tests/test_dolphin_defaults.py
          python source/tests/test_factory_reset.py
          python source/tests/test_update.py
          python source/tests/test_rc2_evidence.py
          python source/tests/test_update_notifications.py
          AYUSOS_REQUIRE_NATIVE_RESTIC=1 python source/tests/test_backup.py
          python source/tests/test_backup_notice.py
          touch $out
        '';
      update-tool = let
        command = (installed "xfce").config.systemd.services.ayusos-update.serviceConfig.ExecStart;
      in pkgs.runCommand "ayusos-update-tool" {} ''
        test -x ${command}
        touch "$out"
      '';
      installed-configs = let
        bluetoothMatches = desktop: cfg: let
          names = map nixpkgs.lib.getName cfg.environment.systemPackages;
        in cfg.hardware.bluetooth.enable
          && cfg.services.blueman.enable == (desktop == "xfce")
          && builtins.elem "blueman" names == (desktop == "xfce")
          && builtins.elem "bluedevil" names == (desktop == "kde");
        appsMatch = desktop: cfg: let
          names = map nixpkgs.lib.getName cfg.environment.systemPackages;
          has = name: builtins.elem name names;
          kde = desktop == "kde";
          plasmaApps = [ "okular" "haruna" "gwenview" "kate" "ark" "konsole" "dolphin" ];
          xfceApps = [ "atril" "parole" "ristretto" "mousepad" "xarchiver" "xfce4-terminal" ];
          mime = cfg.xdg.mime.defaultApplications;
        in cfg.services.displayManager.sddm.enable == kde
          && cfg.services.xserver.displayManager.lightdm.enable == (!kde)
          && cfg.services.flatpak.enable
          && cfg.programs.gnome-disks.enable && cfg.services.udisks2.enable
          && has "gnome-disk-utility"
          && has "chromium" && !has "google-chrome"
          && builtins.fromJSON cfg.environment.etc."chromium/initial_preferences".text == {
            browser.theme = {
              user_color2 = -14244198;
              color_variant2 = 1;
              color_scheme2 = 0;
            };
            extensions.theme.id = "user_color_theme_id";
          }
          && mime."text/html" == "chromium-browser.desktop"
          && mime."x-scheme-handler/http" == "chromium-browser.desktop"
          && mime."x-scheme-handler/https" == "chromium-browser.desktop"
          && !builtins.any has [ "discover" "gnome-software" "ayusos-store" "bazaar" ]
          && has "ayusos-bazaar-panel-launcher"
          && has "xfce4-docklike-plugin" == (!kde)
          && has "ayusos-xfce-balance-spacer" == (!kde)
          && (cfg.environment.etc ? "xdg/xfce4/panel/default.xml") == (!kde)
          && (cfg.environment.etc ? "xdg/xfce4/panel/docklike.rc") == (!kde)
          && (cfg.systemd.user.services ? ayusos-dolphin-trash-defaults) == kde
          && builtins.all has (if kde then plasmaApps else xfceApps)
          && !builtins.any has (if kde then xfceApps else plasmaApps ++ [ "partitionmanager" ])
          && mime."application/pdf" == (if kde then "org.kde.okular.desktop" else "atril.desktop")
          && mime."video/mp4" == (if kde then "org.kde.haruna.desktop" else "org.xfce.Parole.desktop")
          && mime."audio/mpeg" == mime."video/mp4"
          && mime."application/zip" == (if kde then "org.kde.ark.desktop" else "xarchiver.desktop");
        checkDesktop = desktop: let
          cfg = (installed desktop).config;
          names = map nixpkgs.lib.getName cfg.environment.systemPackages;
        in
          assert cfg.systemd.timers.ayusos-bazaar.enable;
          assert cfg.ayusos.maintenance.autoApply;
          assert (builtins.fromJSON cfg.environment.etc."ayusos/testing-channel.json".text).channel == "RC2-TESTING";
          assert (builtins.fromJSON cfg.environment.etc."ayusos/testing-channel.json".text).autoApply;
          assert cfg.systemd.timers.ayusos-update.timerConfig.Persistent;
          assert cfg.systemd.timers.ayusos-update.timerConfig.OnCalendar == "daily";
          assert cfg.ayusos.maintenance.backup.repository == null;
          assert !(cfg.systemd.timers ? ayusos-backup);
          assert !(builtins.fromJSON cfg.environment.etc."ayusos/backup-public.json".text).enabled;
          assert cfg.environment.etc ? "xdg/autostart/ayusos-update-notifications.desktop";
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.environment.etc ? "xdg/autostart/ayusos-update-notifications.desktop");
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.environment.etc ? "ayusos/backup-public.json");
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.systemd.timers ? ayusos-update);
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.environment.etc ? "ayusos/testing-channel.json");
          assert self.nixosConfigurations."ayusos-${desktop}".config.image.fileName == "AyusOS-NixOS-RC2-TESTING-${desktop}.iso";
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.systemd.timers ? ayusos-bazaar);
          assert !self.nixosConfigurations."ayusos-${desktop}".config.nixpkgs.config.allowUnfree;
          assert self.nixosConfigurations."ayusos-${desktop}".config.ayusos.graphics == "auto";
          assert cfg.i18n.defaultLocale == "es_ES.UTF-8";
          assert self.nixosConfigurations."ayusos-${desktop}".config.i18n.defaultLocale == "es_ES.UTF-8";
          assert builtins.elem "/share/locale" cfg.environment.pathsToLink;
          assert appsMatch desktop cfg;
          assert appsMatch desktop self.nixosConfigurations."ayusos-${desktop}".config;
          assert bluetoothMatches desktop cfg;
          assert bluetoothMatches desktop self.nixosConfigurations."ayusos-${desktop}".config;
          assert cfg.system.nixos.extraOSReleaseArgs.LOGO == "ayusos";
          assert !cfg.programs.kde-pim.enable;
          assert builtins.all (name: builtins.elem name names) [ "fastfetch" "btop" "htop" ];
          builtins.unsafeDiscardStringContext cfg.system.build.toplevel.drvPath;
      in pkgs.writeText "ayusos-installed-configs.json"
        (builtins.toJSON (nixpkgs.lib.genAttrs [ "kde" "xfce" ] checkDesktop));
      # Compile the actual installed entry points, not only their Nix recipes.
      maintenance-entrypoints = let
        packages = (installed "kde").config.environment.systemPackages;
        selected = builtins.filter (p: let name = nixpkgs.lib.getName p; in
          nixpkgs.lib.hasPrefix "ayusos-update-notifications" name
          || nixpkgs.lib.hasPrefix "ayusos-update-status" name
          || nixpkgs.lib.hasPrefix "ayusos-backup" name) packages;
        entrypoints = pkgs.buildEnv {
          name = "ayusos-maintenance-test-env";
          paths = selected;
          pathsToLink = [ "/bin" "/share/applications" ];
        };
      in pkgs.runCommand "ayusos-maintenance-entrypoints" {} ''
        test -x ${entrypoints}/bin/ayusos-update-notifications
        test -x ${entrypoints}/bin/ayusos-backup
        test -x ${entrypoints}/bin/ayusos-backup-guide
        test -s ${entrypoints}/share/applications/ayusos-update-status.desktop
        test -s ${entrypoints}/share/applications/ayusos-backup-guide.desktop
        touch "$out"
      '';
      branding = self.packages.x86_64-linux.branding;
      bazaar-panel = import ./packages/bazaar-panel.nix { inherit pkgs; };
      xfce-balance-spacer = import ./packages/xfce-balance-spacer.nix { inherit pkgs; };
      xfce-theme = import ./packages/xfce-theme.nix {
        pkgs = nixpkgs.legacyPackages.x86_64-linux;
      };
    };
  };
}
