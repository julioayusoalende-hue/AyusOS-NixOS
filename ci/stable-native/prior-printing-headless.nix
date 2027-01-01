{ pkgs, candidateModule, backend ? "iptables" }:
assert builtins.elem backend [ "iptables" "nftables" ];
pkgs.testers.runNixOSTest {
  name = "ayusos-network-printing-${backend}";
  node.pkgsReadOnly = false;
  nodes = {
    # Exact shared product module, no DE login, installation, or boot automation.
    client = { lib, ... }: {
      imports = [ candidateModule ];
      system.stateVersion = "26.11";
      virtualisation.memorySize = 1024;
      virtualisation.vlans = [ 1 ];
      networking.nftables.enable = backend == "nftables";
      environment.systemPackages = [ pkgs.cups pkgs.avahi pkgs.iproute2 pkgs.curl ];
    };
    printer = { ... }: {
      system.stateVersion = "26.11";
      virtualisation.memorySize = 512;
      virtualisation.vlans = [ 1 ];
      networking.firewall.allowedTCPPorts = [ 8631 8632 ]; # Simulator only
      services.avahi = {
        enable = true;
        openFirewall = true; # Simulator only; exact client is not overridden
        settings.publish = { disable-publishing = false; disable-user-service-publishing = false; publish-addresses = true; };
      };
      environment.systemPackages = [ pkgs.cups pkgs.avahi pkgs.iproute2 pkgs.curl pkgs.python3 ];
    };
  };
  testScript = ''
    import re
    import shlex
    from urllib.parse import parse_qs, urlsplit
    import time

    start_all()
    printer.wait_for_unit("avahi-daemon.service")
    client.wait_for_unit("avahi-daemon.service")
    client.wait_for_unit("firewall.service")
    # Test driver private VLAN, no guest uplink/default IPv4 or IPv6 route.
    for node in [client, printer]:
        node.succeed("test -z \"$(ip route show default)\"; test -z \"$(ip -6 route show default)\"")
    address = printer.succeed("ip -4 -o addr show dev eth1 scope global | awk '{print $4}' | cut -d/ -f1").strip()
    assert re.fullmatch(r"192\.168\.1\.\d+", address), address
    ip6 = printer.succeed("ip -6 -o addr show dev eth1 scope global | awk '{print $4}' | cut -d/ -f1").strip()
    assert re.fullmatch(r"2001:db8:1::[0-9a-f]+",ip6),ip6
    # Simulator ports only; advertised vs explicit IP-only, no HP dependency.
    # CUPS 2.4.20 attempts unchecked avahi_entry_group_new while the
    # daemon is still REGISTERING. Only the simulator changes: both IPP
    # responders suppress built-in DNS-SD, then a state-aware Avahi client
    # publishes the advertised endpoint after real health checks.
    printer.wait_until_succeeds("busctl call org.freedesktop.Avahi / org.freedesktop.Avahi.Server GetState | grep -x 'i 2'")
    printer.succeed("busctl call org.freedesktop.Avahi / org.freedesktop.Avahi.Server GetHostNameFqdn | grep -F printer.local")
    printer.succeed("mkdir -p /tmp/advertised /tmp/manual")
    printer.succeed("systemd-run --unit advertised-printer --property=Type=simple ${pkgs.cups}/bin/ippeveprinter -d /tmp/advertised -p 8631 -r off -k -v AyusOSGenericIPP")
    printer.succeed("systemd-run --unit manual-printer --property=Type=simple ${pkgs.cups}/bin/ippeveprinter -d /tmp/manual -p 8632 -r off -k -v AyusOSGenericManual")
    printer.wait_until_succeeds("ss -H -ltn 'sport = :8631' | grep -q :8631")
    printer.wait_until_succeeds("ss -H -ltn 'sport = :8632' | grep -q :8632")
    health = """{
      NAME "Simulator IPP health and DNS-SD attributes"
      OPERATION Get-Printer-Attributes
      GROUP operation-attributes-tag
      ATTR charset attributes-charset utf-8
      ATTR language attributes-natural-language en
      ATTR uri printer-uri $uri
      ATTR keyword requested-attributes printer-uuid,printer-make-and-model,document-format-supported
      STATUS successful-ok
      EXPECT printer-uuid
      EXPECT document-format-supported
      EXPECT printer-make-and-model
    }"""
    printer.succeed("printf %s " + shlex.quote(health) + " > /tmp/health.test")
    for addr in [address, f"[{ip6}]"]:
        for port in [8631, 8632]:
            printer.wait_until_succeeds(f"ipptool -tv ipp://{addr}:{port}/ipp/print /tmp/health.test", timeout=45)
    attrs = printer.succeed(f"ipptool -tv ipp://{address}:8631/ipp/print /tmp/health.test")
    uuid_match = re.search(r"printer-uuid +[(][^)]*[)] += urn:uuid:([0-9a-fA-F-]{36})", attrs)
    formats_match = re.search(r"document-format-supported +[(][^)]*[)] += (.+)", attrs)
    model_match = re.search(r"printer-make-and-model +[(][^)]*[)] += (.+)", attrs)
    assert uuid_match is not None and formats_match is not None and model_match is not None, attrs
    formats = [v.strip() for v in formats_match.group(1).split(",") if v.strip() != "application/octet-stream"]
    assert formats and all(re.fullmatch(r"[a-zA-Z0-9.+-]+/[a-zA-Z0-9.+-]+", v) for v in formats), attrs
    txt = ["rp=ipp/print", "pdl=" + ",".join(formats), "UUID=" + uuid_match.group(1), "ty=" + model_match.group(1).strip(), "txtvers=1", "qtotal=1"]
    # No _ipps/TLS claim: simulator lacks trusted TLS server credentials.
    printer.succeed("systemd-run --unit ipp-advertiser --property=Type=simple avahi-publish-service --subtype=_print._sub._ipp._tcp AyusOSGenericIPP _ipp._tcp 8631 " + shlex.join(txt))
    printer.wait_until_succeeds("timeout 20 avahi-browse -rtp _ipp._tcp >/tmp/server-discovery && grep -E '^=.*;IPv4;AyusOSGenericIPP;_ipp._tcp;local;printer.local;[^;]+;8631;.*rp=ipp/print' /tmp/server-discovery && grep -E '^=.*;IPv6;AyusOSGenericIPP;_ipp._tcp;local;printer.local;[^;]+;8631;.*rp=ipp/print' /tmp/server-discovery", timeout=60)
    printer.fail("grep -F AyusOSGenericManual /tmp/server-discovery")
    printer.succeed("systemctl is-active --quiet advertised-printer && systemctl is-active --quiet manual-printer && systemctl is-active --quiet ipp-advertiser")
    print("SIMULATOR_IPP_DUALSTACK_AND_EXPLICIT_AVAHI_ADVERTISEMENT_HEALTHY")
    client.succeed("lpstat -r")
    client.succeed("ss -H -ltn | awk '$4 ~ /:631$/ {seen++; if($4!=\"127.0.0.1:631\" && $4!=\"[::1]:631\") bad=1} END{exit !(seen>0 && !bad)}'")
    printer.fail("curl --fail --connect-timeout 2 http://" + client.name + ":631/")
    client.fail("systemctl is-active --quiet cups-browsed.service")
    client.fail("systemctl is-active --quiet saned.socket")
    client.fail("ss -H -lun | grep -E ':427([[:space:]]|$)'")
    # Existing queue and default established by explicit operator action.
    manual = f"ipp://{address}:8632/ipp/print"
    client.succeed(f"lpadmin -p lab-existing -E -v {manual} -m everywhere -o printer-is-shared=false; lpadmin -d lab-existing")
    with subtest("DNS-SD, IPv4/IPv6 NSS, and absent manual advertisement"):
        client.wait_until_succeeds("timeout 20 avahi-browse -rtp _ipp._tcp >/tmp/discovery && grep -E '^=.*;IPv4;AyusOSGenericIPP;' /tmp/discovery && grep -E '^=.*;IPv6;AyusOSGenericIPP;' /tmp/discovery", timeout=90)
        client.fail("grep -F AyusOSGenericManual /tmp/discovery")
        client.succeed("getent ahostsv4 printer.local | grep -F " + address)
        client.succeed("getent ahostsv6 printer.local | grep -F " + ip6)
        client.wait_until_succeeds("timeout 30 lpinfo -v | tee /tmp/lpinfo | grep -Ei 'dnssd://.*AyusOSGenericIPP'", timeout=60)
        client.fail("grep -F AyusOSGenericManual /tmp/lpinfo")
        client.fail("lpstat -p | grep -F AyusOSGenericIPP")
        # Record IPPS advertisement if present; never claim authenticated TLS
        # without an explicit trust fixture, and never disable verification.
        print(client.execute("timeout 20 avahi-browse -rtp _ipps._tcp")[1])
    with subtest("Explicit standard and manual driverless printer jobs"):
        # Use the actual CUPS backend discovery URI, not a constructed IPP
        # address. Exact advertised service and UUID must both match.
        discovered = []
        for line in client.succeed("cat /tmp/lpinfo").splitlines():
            parts = line.split(maxsplit=1)
            if len(parts) != 2 or parts[0] != "network":
                continue
            uri = urlsplit(parts[1])
            if (uri.scheme == "dnssd" and uri.netloc.rstrip(".").casefold() == "ayusosgenericipp._ipp._tcp.local"
                and uri.path == "/" and parse_qs(uri.query).get("uuid") == [uuid_match.group(1)]):
                discovered.append(parts[1])
        assert len(discovered) == 1, discovered
        print("ACTUAL_DISCOVERED_CUPS_URI", discovered[0])
        client.succeed("lpadmin -p lab-discovered -E -v " + shlex.quote(discovered[0]) + " -m everywhere -o printer-is-shared=false")
        client.succeed(f"lpadmin -p lab-manual -E -v {manual} -m everywhere -o printer-is-shared=false")
        for queue in ["lab-discovered", "lab-manual"]:
            client.succeed(f"printf 'AyusOS test print {queue}\\n' > /tmp/test-page.txt; lp -d {queue} -t {queue}-confirmed /tmp/test-page.txt")
            client.wait_until_succeeds(f"lpstat -W completed -o {queue} | grep -F {queue}-", timeout=120)
        for directory in ["advertised", "manual"]:
            printer.wait_until_succeeds(f"find /tmp/{directory} -maxdepth 1 -type f -size +0c -print -quit | grep -q .", timeout=120)
        # Query actual simulator completed state, not just local spool success.
        test = """{
          NAME "Completed remote test job"
          OPERATION Get-Jobs
          GROUP operation-attributes-tag
          ATTR charset attributes-charset utf-8
          ATTR language attributes-natural-language en
          ATTR uri printer-uri $uri
          ATTR keyword which-jobs completed
          ATTR keyword requested-attributes job-name,job-id,job-state
          STATUS successful-ok
          EXPECT job-name WITH-VALUE $job
          EXPECT job-state WITH-VALUE 9
        }"""
        printer.succeed("printf %s " + shlex.quote(test) + " > /tmp/completed.test")
        for port, queue in [(8631,"lab-discovered"),(8632,"lab-manual")]:
            printer.wait_until_succeeds(f"ipptool -tv -d job={queue}-confirmed ipp://{address}:{port}/ipp/print /tmp/completed.test", timeout=90)
        client.succeed("lpstat -d | grep -F lab-existing; lpstat -v lab-existing | grep -F " + manual)
    with subtest("Actual packet filtering by link-scoped TTL, iptables"):
        if ${if backend == "iptables" then "True" else "False"}:
            printer.succeed("systemctl stop ipp-advertiser advertised-printer manual-printer avahi-daemon.socket avahi-daemon.service")
            # Fresh source addresses avoid matching pre-existing mDNS conntrack state.
            printer.succeed("ip addr add 192.168.1.250/24 dev eth1; ip -6 addr add 2001:db8:1::250/64 dev eth1 nodad")
            ca4 = client.succeed("ip -4 -o addr show dev eth1 scope global | awk '{print $4}' | cut -d/ -f1").strip()
            ca6 = client.succeed("ip -6 -o addr show dev eth1 scope global | awk '{print $4}' | cut -d/ -f1").strip()
            def counts(family):
                command = "iptables-save -c" if family == 4 else "ip6tables-save -c"
                key = "--ttl-eq 255" if family == 4 else "--hl-eq 255"
                rules = client.succeed(command)
                accepted = [l for l in rules.splitlines() if "-A nixos-fw " in l and key in l and "--sport 5353" in l and "--dport 5353" in l and "-j nixos-fw-accept" in l]
                rejected = [l for l in rules.splitlines() if l.endswith("-A nixos-fw -j nixos-fw-log-refuse")]
                assert len(accepted)==1 and len(rejected)==1, rules
                values = []
                for line in accepted + rejected:
                    match = re.match(r"^\[(\d+):", line)
                    assert match is not None, line
                    values.append(int(match.group(1)))
                return tuple(values)
            def send(family,ttl,dst):
                fam = "AF_INET6" if family==6 else "AF_INET"
                proto = "IPPROTO_IPV6" if family==6 else "IPPROTO_IP"
                opt = "IPV6_UNICAST_HOPS" if family==6 else "IP_TTL"
                addr = "2001:db8:1::250" if family==6 else "192.168.1.250"
                code = f"import socket; s=socket.socket(socket.{fam},socket.SOCK_DGRAM); s.setsockopt(socket.{proto},socket.{opt},{ttl}); s.bind(({addr!r},5353)); [s.sendto(b'ayusos-fixture-only',({dst!r},5353)) for _ in range(3)]"
                printer.succeed("python3 -c "+shlex.quote(code))
            for family,dst in [(4,ca4),(6,ca6)]:
                count_before=counts(family)
                send(family,64,dst)
                time.sleep(1)
                count_bad=counts(family)
                assert count_bad[0]==count_before[0] and count_bad[1]>=count_before[1]+3,(family,count_before,count_bad)
                send(family,255,dst)
                time.sleep(1)
                count_good=counts(family)
                assert count_good[0]>=count_bad[0]+3,(family,count_bad,count_good)
                print("ACTUAL_LINK_SCOPED_FIREWALL_COUNTERS",family,count_before,count_bad,count_good)
    print("AYUSOS_MINIMAL_NATIVE_DISCOVERY_AND_PRINT_PASS")
  '';
}
