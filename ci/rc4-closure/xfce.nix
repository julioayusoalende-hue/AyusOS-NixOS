{ pkgs, source }:
pkgs.testers.runNixOSTest {
  name = "ayusos-rc4-exact-xfce-closure-native";
  enableOCR = true;
  node.pkgsReadOnly = false;
  nodes.client = { lib, ... }: {
    imports = [ (source + "/modules/xfce.nix") (source + "/modules/maintenance.nix") ];
    system.stateVersion = "26.11";
    users.users.rc3test = { isNormalUser = true; uid = 1000; initialPassword = "rc4-lab-only"; };
    services.displayManager.autoLogin = { enable = true; user = "rc3test"; };
    ayusos.maintenance.enable = true;
    # Test-only extra NAT link, no port forwarding; real Flathub HTTPS/signatures.
    virtualisation.vlans = [];
    virtualisation.restrictNetwork = lib.mkForce false;
    virtualisation.qemu.networkingOptions = lib.mkForce [
      "-netdev user,id=qaexternal"
      "-device virtio-net-pci,netdev=qaexternal,mac=52:54:01:23:45:67"
    ];
    services.udev.extraRules = ''SUBSYSTEM=="net", ACTION=="add", ATTR{address}=="52:54:01:23:45:67", NAME="qa0"'';
    networking.interfaces.qa0.useDHCP = true;
    networking.networkmanager.unmanaged = [ "interface-name:qa0" ];
    # Start signed provisioning explicitly after checking NAT, avoid racing timers.
    systemd.timers.ayusos-bazaar.enable = false;
    systemd.timers.ayusos-default-flatpaks.enable = false;
    systemd.timers.ayusos-flatpak-system.enable = false;
    systemd.user.timers.ayusos-flatpak-user.enable = false;
    systemd.timers.ayusos-update.enable = false;
    systemd.timers.ayusos-cleanup.enable = false;
    virtualisation.memorySize = 6144;
    virtualisation.cores = 2;
    virtualisation.graphics = true;
    virtualisation.diskSize = 32768;
    environment.systemPackages = [ pkgs.python3 pkgs.xdotool pkgs.curl ];
  };
  testScript = builtins.readFile ./xfce.py;
}
