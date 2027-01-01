{ config, lib, pkgs, ... }:
let
  # One open HPLIP package for CUPS, SANE and the HP Device Manager menu.
  # Upstream HPLIP's graphical suite requires PyQt5 and the native Qt wrapper.
  # Keep the optional proprietary plugin strictly excluded.
  hp = pkgs.hplip.override { withPlugin = false; withQt5 = true; };
  # NixOS Avahi's upstream openFirewall opens UDP 5353 on every interface.
  # Keep that off by default and accept only link-scoped multicast plus
  # RFC 6762 same-link unicast replies. No other discovery protocol is opened.
  mdns = config.services.avahi;
  fw = config.networking.firewall;
  scopedDiscovery = mdns.enable && !mdns.openFirewall && fw.enable;
  mdns6 = mdns.settings.server."use-ipv6";
in {
  services.printing = {
    enable = true;
    drivers = [ hp ];
    listenAddresses = lib.mkDefault [ "localhost:631" ];
    allowFrom = lib.mkDefault [ "localhost" ];
    defaultShared = lib.mkDefault false;
    browsing = lib.mkDefault false;
    # Client DNS-SD discovery remains available; do not auto-import remote
    # CUPS queues or silently enable a print-serving/browsed service.
    browsed.enable = lib.mkDefault false;
    openFirewall = lib.mkDefault false;
  };
  services.avahi = {
    enable = lib.mkDefault true;
    nssmdns4 = lib.mkDefault mdns.enable;
    nssmdns6 = lib.mkDefault (mdns.enable && config.networking.enableIPv6);
    openFirewall = lib.mkDefault false;
    wideArea = lib.mkDefault false;
    settings = {
      publish = {
        disable-publishing = lib.mkDefault true;
        disable-user-service-publishing = lib.mkDefault true;
        publish-addresses = lib.mkDefault false;
        publish-hinfo = lib.mkDefault false;
        publish-workstation = lib.mkDefault false;
        publish-domain = lib.mkDefault false;
      };
      reflector.enable-reflector = lib.mkDefault false;
      wide-area.enable-wide-area = lib.mkDefault false;
    };
  };
  # Standard mDNS multicast destination is link-local, not forwarded.
  # RFC 6762 also permits unicast responses from UDP 5353 with TTL/Hop Limit
  # 255; accept only local destination addresses, not arbitrary routed UDP.
  # The existing stateful firewall already allows established responses.
  networking.firewall.extraCommands = lib.mkIf (scopedDiscovery && fw.backend == "iptables") (
    lib.optionalString mdns.settings.server."use-ipv4" ''
      iptables -w -A nixos-fw -p udp -d 224.0.0.251 --sport 5353 --dport 5353 -j nixos-fw-accept
      iptables -w -A nixos-fw -p udp --sport 5353 --dport 5353 -m ttl --ttl-eq 255 -m addrtype --dst-type LOCAL -j nixos-fw-accept
    '' + lib.optionalString mdns6 ''
      ip6tables -w -A nixos-fw -p udp -d ff02::fb --sport 5353 --dport 5353 -j nixos-fw-accept
      ip6tables -w -A nixos-fw -p udp --sport 5353 --dport 5353 -m hl --hl-eq 255 -m addrtype --dst-type LOCAL -j nixos-fw-accept
    ''
  );
  networking.firewall.extraInputRules = lib.mkIf (scopedDiscovery && fw.backend == "nftables") (
    lib.optionalString mdns.settings.server."use-ipv4" ''
      ip daddr 224.0.0.251 udp sport 5353 udp dport 5353 accept
      ip ttl 255 udp sport 5353 udp dport 5353 fib daddr type local accept
    '' + lib.optionalString mdns6 ''
      ip6 daddr ff02::fb udp sport 5353 udp dport 5353 accept
      ip6 hoplimit 255 udp sport 5353 udp dport 5353 fib daddr type local accept
    ''
  );
  hardware.sane = {
    enable = true;
    extraBackends = [ hp pkgs.sane-airscan ];
    openFirewall = lib.mkDefault false;
  };
  services.saned.enable = lib.mkDefault false;
  # The upstream SANE module grants local active-seat users USB scanner access
  # using uaccess; it does not require adding every user to a persistent group.
}
