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
      # Explicitly run on dedicated CI runners; not full ISO builds and not release gates yet.
      rc3-native-kde = import ./tests/rc3-native.nix { inherit pkgs; desktop = "kde"; };
      rc3-native-xfce = import ./tests/rc3-native.nix { inherit pkgs; desktop = "xfce"; };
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
          python -m unittest discover -s source/tests -p test_bazaar.py
          python source/tests/test_default_apps.py
          python source/tests/test_avatars.py
          python source/tests/check_resources.py
          python source/tests/test_kde_animations.py
          python source/tests/test_plasma_panel.py
          python source/tests/test_xfce_panel.py
          AYUSOS_REQUIRE_NATIVE_KCONFIG=1 python source/tests/test_dolphin_defaults.py
          python source/tests/test_factory_reset.py
          python source/tests/test_update.py
          python source/tests/test_stable_policy.py
          python -m unittest discover -s source/tests -p "test_stable_coordinator.py"
          python -m unittest discover -s source/tests -p "test_stable_transaction_fixture.py"
          python -m unittest discover -s source/tests -p "test_stable_files*.py"
          python -m unittest discover -s source/tests -p "test_stable_gui.py"
          python source/tests/test_rc2_evidence.py
          python source/tests/test_update_notifications.py
          AYUSOS_REQUIRE_NATIVE_RESTIC=1 python source/tests/test_backup.py
          python source/tests/test_backup_notice.py
          touch $out
        '';
      update-tool = let
        command = (installed "xfce").config.systemd.services.ayusos-stable-update.serviceConfig.ExecStart;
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
          && builtins.length (builtins.filter (name: name == "thunderbird") names) == 1
          && has "skanlite" == kde && has "simple-scan" == (!kde)
          && !has "qbittorrent" && !has "isoimagewriter"
          && cfg.services.printing.enable && cfg.hardware.sane.enable
          && cfg.services.printing.listenAddresses == [ "localhost:631" ]
          && !cfg.services.printing.openFirewall && !cfg.services.printing.defaultShared
          && !cfg.services.printing.browsing && !cfg.services.saned.enable && !cfg.hardware.sane.openFirewall
          && cfg.services.system-config-printer.enable
          && builtins.any (p: toString p == toString (pkgs.hplip.override { withPlugin = false; withQt5 = true; })) cfg.services.printing.drivers
          && builtins.any (p: toString p == toString (pkgs.hplip.override { withPlugin = false; withQt5 = true; })) cfg.hardware.sane.extraBackends
          && builtins.any (p: toString p == toString pkgs.sane-airscan) cfg.hardware.sane.extraBackends
          && !cfg.services.samba.enable
          && (if kde then has "kio-extras" && has "kio-fuse" && has "print-manager" else cfg.services.gvfs.enable && has "gvfs")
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
          assert cfg.systemd.timers.ayusos-default-flatpaks.enable;
          assert builtins.elem "ayusos-install-default-flatpaks" names;
          assert !(builtins.elem "ayusos-install-default-flatpaks" (map nixpkgs.lib.getName self.nixosConfigurations."ayusos-${desktop}".config.environment.systemPackages));
          assert cfg.systemd.services.ayusos-default-flatpaks.serviceConfig.RestartSec == "5min";
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.systemd.timers ? ayusos-default-flatpaks);
          # First stable candidate, separate signed stable feed on installed targets only.
          assert cfg.ayusos.maintenance.autoApply;
          assert cfg.environment.etc ? "ayusos/stable-channel.json";
          assert cfg.environment.etc ? "ayusos/stable-update-public.pem";
          assert cfg.environment.etc ? "ayusos/stable-managed-source.json";
          assert (builtins.fromJSON cfg.environment.etc."ayusos/stable-channel.json".text).channel == "STABLE";
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.environment.etc ? "ayusos/stable-channel.json");
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.environment.etc ? "ayusos/stable-update-public.pem");
          assert cfg.services.avahi.enable && !cfg.services.avahi.openFirewall;
          assert !cfg.services.printing.browsed.enable;
          assert !(cfg.environment.etc ? "ayusos/testing-channel.json");
          assert !(cfg.environment.etc ? "ayusos/update-public.pem");
          assert cfg.systemd.timers.ayusos-stable-update.timerConfig.Persistent;
          assert cfg.systemd.timers.ayusos-stable-update.timerConfig.OnCalendar == "daily";
          assert cfg.ayusos.maintenance.backup.repository == null;
          assert !(cfg.systemd.timers ? ayusos-backup);
          assert !(builtins.fromJSON cfg.environment.etc."ayusos/backup-public.json".text).enabled;
          assert cfg.environment.etc ? "xdg/autostart/ayusos-stable-update-notifications.desktop";
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.environment.etc ? "xdg/autostart/ayusos-stable-update-notifications.desktop");
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.environment.etc ? "ayusos/backup-public.json");
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.systemd.timers ? ayusos-stable-update);
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.environment.etc ? "ayusos/testing-channel.json");
          assert self.nixosConfigurations."ayusos-${desktop}".config.image.fileName == "AyusOS-NixOS-1.0-STABLE-${desktop}.iso";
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
          assert cfg.services.accounts-daemon.enable;
          assert cfg.environment.etc ? "skel/.face";
          assert cfg.environment.etc ? "xdg/autostart/ayusos-avatar.desktop";
          assert self.nixosConfigurations."ayusos-${desktop}".config.services.accounts-daemon.enable;
          assert cfg.system.nixos.extraOSReleaseArgs.LOGO == "ayusos";
          assert cfg.system.nixos.extraOSReleaseArgs.AYUSOS_RELEASE == "1.0-STABLE";
          assert self.nixosConfigurations."ayusos-${desktop}".config.system.nixos.extraOSReleaseArgs.AYUSOS_RELEASE == "1.0-STABLE";
          assert cfg.environment.etc ? "xdg/autostart/ayusos-default-flatpaks-notice.desktop";
          assert !(self.nixosConfigurations."ayusos-${desktop}".config.environment.etc ? "xdg/autostart/ayusos-default-flatpaks-notice.desktop");
          assert !cfg.programs.kde-pim.enable;
          assert builtins.all (name: builtins.elem name names) [ "fastfetch" "btop" "htop" ];
          builtins.unsafeDiscardStringContext cfg.system.build.toplevel.drvPath;
      in pkgs.writeText "ayusos-installed-configs.json"
        (builtins.toJSON (nixpkgs.lib.genAttrs [ "kde" "xfce" ] checkDesktop));
      # Compile the actual installed entry points, not only their Nix recipes.
      maintenance-entrypoints = let
        packages = (installed "kde").config.environment.systemPackages;
        selected = builtins.filter (p: let name = nixpkgs.lib.getName p; in
          nixpkgs.lib.hasPrefix "ayusos-stable-update-gui" name
          || nixpkgs.lib.hasPrefix "ayusos-stable-update-status" name
          || nixpkgs.lib.hasPrefix "ayusos-stable-update" name
          || nixpkgs.lib.hasPrefix "ayusos-backup" name) packages;
        entrypoints = pkgs.buildEnv {
          name = "ayusos-maintenance-test-env";
          paths = selected;
          pathsToLink = [ "/bin" "/share/applications" ];
        };
      in pkgs.runCommand "ayusos-maintenance-entrypoints" {} ''
        test -x ${entrypoints}/bin/ayusos-stable-update-gui
        test -x ${entrypoints}/bin/ayusos-backup
        test -x ${entrypoints}/bin/ayusos-backup-guide
        test -s ${entrypoints}/share/applications/ayusos-stable-update-status.desktop
        test -s ${entrypoints}/share/applications/ayusos-backup-guide.desktop
        touch "$out"
      '';
      # Verify actual package payloads from the pinned Nixpkgs, not only attrs.
      # Both SMB clients were already present upstream; guard their real worker
      # binaries so a future pin cannot silently remove native SMB support.
      rc3-default-apps = let
        tb = import ./packages/thunderbird-es.nix { inherit pkgs; };
        hp = pkgs.hplip.override { withPlugin = false; withQt5 = true; };
        cfg = (installed "kde").config;
        sane = cfg.environment.etc."sane-libs".source;
      in pkgs.runCommand "ayusos-default-apps-payload" { nativeBuildInputs = [ pkgs.python3 ]; } ''
        test -x ${tb}/bin/thunderbird
        test -s ${tb}/lib/thunderbird/distribution/extensions/langpack-es-ES@thunderbird.mozilla.org.xpi
        grep -F 'defaultPref("intl.locale.requested", "es-ES");' ${tb}/lib/thunderbird/mozilla.cfg
        python3 - ${tb}/lib/thunderbird/distribution/extensions/langpack-es-ES@thunderbird.mozilla.org.xpi <<'PY'
        import hashlib, json, pathlib, sys, zipfile
        p = pathlib.Path(sys.argv[1])
        assert hashlib.sha256(p.read_bytes()).hexdigest() == 'ca5c70a1bb5ce81506c04a2cb14319afdd7a7e60ad81d815d7bb451983bc8f13'
        with zipfile.ZipFile(p) as z:
            m = json.loads(z.read('manifest.json'))
            assert m['langpack_id'] == 'es-ES'
            g = m['browser_specific_settings']['gecko']
            assert g['id'] == 'langpack-es-ES@thunderbird.mozilla.org'
            assert g['strict_min_version'] == '162.0' and g['strict_max_version'] == '162.*'
        PY
        test -x ${pkgs.kdePackages.skanlite}/bin/skanlite
        test -x ${pkgs.simple-scan}/bin/simple-scan
        test -n "$(find ${hp}/lib/sane -name 'libsane-hpaio.so*' -print -quit)"
        test -n "$(find ${hp}/lib/cups/backend -name hp -print -quit)"
        test -x ${hp}/bin/hp-toolbox
        test -n "$(grep -l '^Exec=.*hp-toolbox' ${hp}/share/applications/*.desktop)"
        test ! -f ${hp}/share/hplip/plugin.spec
        test -n "$(find -L ${sane} -name 'libsane-airscan.so*' -print -quit)"
        test -z "$(find ${hp}/share/hplip -path '*/plugins/*' -name '*.so' -print -quit)"
        test -n "$(find ${pkgs.kdePackages.kio-extras} -name smb.so -print -quit)"
        test -n "$(find -L ${pkgs.kdePackages.kio-fuse} -name kio-fuse -type f -print -quit)"
        test -n "$(find -L ${pkgs.gvfs} -name gvfsd-smb -type f -print -quit)"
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
