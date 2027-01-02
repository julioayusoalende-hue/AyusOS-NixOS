# Isolated test laboratory; never imported by the released product.
let
  flake = builtins.getFlake (toString ../..);
  pkgs = import flake.inputs.nixpkgs { system = "x86_64-linux"; };
  inherit (pkgs) lib;
  original = pkgs.hplip.override { withPlugin = false; withQt5 = true; };
  hp = original.overrideAttrs (old: {
    patches = (old.patches or []) ++ [ ./hplip-ipp-discovery.patch ];
    postPatch = (old.postPatch or "") + ''
      substituteInPlace base/avahi.py \
        --replace-fail "'avahi-browse', '-prt', service" "'${lib.getExe' pkgs.avahi "avahi-browse"}', '-prt', service" \
        --replace-fail "'avahi-browse', '-kprt', '_printer._tcp'" "'${lib.getExe' pkgs.avahi "avahi-browse"}', '-prt', '_printer._tcp'" \
        --replace-fail "'ip', '-j', '-4', 'route'" "'${lib.getExe' pkgs.iproute2 "ip"}', '-j', '-4', 'route'"
    '';
  });
  # Invoke the exact shipped Qt wizard, not a mock of the discovery logic.
  guiPython = pkgs.python3.withPackages (ps: with ps; [
    pillow pygobject3 reportlab dbus-python distro pyqt5 pyqt5-sip
  ]);
  guiTest = pkgs.writeText "hp-setup-native-test.py" ''
    import os, sys
    from PyQt5.QtWidgets import QApplication
    from ui5.setupdialog import SetupDialog, PAGE_DISCOVERY, PAGE_DEVICES
    assert os.getuid() == 1234
    ip, bad = sys.argv[1:3]
    app = QApplication(["hp-setup-native-test"])
    dlg = SetupDialog(None, "", 1, None, False)
    dlg.show()
    app.processEvents()
    assert dlg.StackedWidget.currentIndex() == PAGE_DISCOVERY
    assert dlg.NetworkRadioButton.isEnabled()
    dlg.NetworkRadioButton.click()
    assert dlg.bus == "net" and not dlg.ManualGroupBox.isChecked()
    assert dlg.NetworkDiscoveryMethodComboBox.currentIndex() == 0
    dlg.NextButton.click()
    app.processEvents()
    assert dlg.StackedWidget.currentIndex() == PAGE_DEVICES
    table = dlg.DevicesTableWidget
    assert table.rowCount() == 1 and table.columnCount() == 4
    uri = table.item(0, 3).text()
    assert uri == f"hp:/net/DeskJet_2700_series?ip={ip}", uri
    assert table.item(0, 1).text() == ip and bad not in uri
    assert dlg.NextButton.isEnabled() and "1 device found" in dlg.DevicesFoundLabel.text()
    print("HP_QT_WIZARD_SUCCESS", uri, dlg.DevicesFoundLabel.text(), flush=True)
    dlg.CancelButton.click()
    app.processEvents()
    assert not dlg.isVisible()
    print("HP_QT_WIZARD_CANCEL_PASS", flush=True)
  '';
  guiRunner = pkgs.writeShellScriptBin "hp-native-gui-test" ''
    set -eu
    platform=$(${pkgs.findutils}/bin/find ${pkgs.qt5.qtbase} -name libqoffscreen.so -print -quit)
    test -n "$platform"
    export QT_QPA_PLATFORM=offscreen
    export QT_QPA_PLATFORM_PLUGIN_PATH="$(dirname "$platform")"
    export PYTHONPATH="${hp}/share/hplip:${hp}/${pkgs.python3.sitePackages}"
    cd ${hp}/share/hplip
    exec ${pkgs.coreutils}/bin/timeout 60 ${pkgs.dbus}/bin/dbus-run-session -- ${guiPython}/bin/python ${guiTest} "$@"
  '';
  # The IEEE 1284 MFG is separate from MDL. The exact upstream models.dat
  # keys this printer as [deskjet_2700_series], not [hp_deskjet_2700_series].
  deviceID = "MFG:Hewlett-Packard;MDL:DeskJet 2700 series;CLS:PRINTER;CMD:PCL3GUI;";
  oid = ".1.3.6.1.4.1.11.2.3.9.1.1.7.0";
  snmpFixture = pkgs.writeShellScript "hp-snmp-fixture" ''
    case "$1:$2" in
      "-g:${oid}") printf '%s\n' '${oid}' string '${deviceID}' ;;
      *) exit 0 ;;
    esac
  '';
  advertise = name: ty: ''
    <?xml version="1.0" standalone='no'?>
    <!DOCTYPE service-group SYSTEM "avahi-service.dtd">
    <service-group><name>${name}</name><service>
    <type>_ipp._tcp</type><port>631</port>
    <txt-record>ty=${ty}</txt-record><txt-record>rp=ipp/print</txt-record>
    <txt-record>pdl=application/pdf,image/urf</txt-record>
    </service></service-group>
  '';
in {
  inherit original hp;
  test = pkgs.testers.runNixOSTest {
    name = "ayusos-hplip-ipp-discovery";
    nodes = {
      client = { lib, ... }: {
        imports = [ ../../modules/peripherals.nix ];
        services.printing.drivers = lib.mkForce [ hp ];
        hardware.sane.extraBackends = lib.mkForce [ hp pkgs.sane-airscan ];
        environment.systemPackages = [ hp pkgs.iproute2 pkgs.net-snmp pkgs.util-linux pkgs.dbus pkgs.usbutils guiRunner ];
        users.users.hptest = { isNormalUser = true; createHome = true; uid = 1234; };
        networking.firewall.enable = true;
        virtualisation.memorySize = 2048;
      };
      printer = { ... }: {
        services.avahi.enable = true;
        services.avahi.openFirewall = true;
        services.avahi.settings.publish = { disable-publishing = false; publish-addresses = true; };
        services.avahi.extraServiceFiles.hp = advertise "HP DeskJet 2700 series LAB" "HP DeskJet 2700 series";
        services.snmpd = {
          enable = true;
          openFirewall = true;
          configText = ''
            rocommunity public
            rocommunity public.1
            pass ${oid} ${snmpFixture}
          '';
        };
      };
      impostor = { ... }: {
        services.avahi.enable = true;
        services.avahi.openFirewall = true;
        services.avahi.settings.publish = { disable-publishing = false; publish-addresses = true; };
        services.avahi.extraServiceFiles.spoof = advertise "HP spoof LAB" "HP spoof LAB";
      };
    };
    testScript = ''
      start_all()
      client.wait_for_unit("avahi-daemon.service")
      client.succeed("systemctl start cups.service")
      client.wait_for_unit("cups.service")
      printer.wait_for_unit("snmpd.service")
      printer.wait_for_unit("avahi-daemon.service")
      impostor.wait_for_unit("avahi-daemon.service")
      ip = printer.succeed("ip -4 -o addr show dev eth1 | awk '{print $4}' | cut -d/ -f1").strip()
      bad = impostor.succeed("ip -4 -o addr show dev eth1 | awk '{print $4}' | cut -d/ -f1").strip()
      assert ip and bad and ip != bad
      client.succeed("avahi-browse --help | grep -F -- '--parsable'")
      client.wait_until_succeeds("avahi-browse -rt _ipp._tcp | grep -F 'HP DeskJet 2700 series LAB'", timeout=40)
      client.wait_until_succeeds("avahi-browse -rt _ipp._tcp | grep -F 'HP spoof LAB'", timeout=40)
      client.succeed("avahi-browse -prt _ipp._tcp >/tmp/ipp-records && cat /tmp/ipp-records")
      client.succeed("avahi-browse -rt _printer._tcp >/tmp/legacy && ! grep -F 'HP DeskJet 2700' /tmp/legacy")
      client.succeed(f"snmpget -v1 -c public {ip} ${oid} | grep -F 'MDL:DeskJet 2700 series'")
      # The physical HP Device Manager is a normal desktop user process. Root HPLIP CLI tries to create state under the immutable Nix store.
      client.succeed("runuser -u hptest -- id -u | grep -Fx 1234")
      records = client.succeed("cat /tmp/ipp-records")
      print("IPP_RECORDS", records)
      code, manual = client.execute(f"runuser -u hptest -- env HOME=/home/hptest hp-makeuri -g {ip} 2>&1")
      print("MANUAL_HP_URI", manual)
      assert code == 0 and f"hp:/net/DeskJet_2700_series?ip={ip}" in manual, manual
      result = client.succeed("runuser -u hptest -- env HOME=/home/hptest hp-probe -bnet -mmdns -o2")
      print(result)
      assert f"hp:/net/DeskJet_2700_series?ip={ip}" in result, result
      assert f"?ip={bad}" not in result, result
      gui = client.succeed(f"runuser -u hptest -- env HOME=/home/hptest LC_ALL=C hp-native-gui-test {ip} {bad}")
      print(gui)
      assert "HP_QT_WIZARD_SUCCESS" in gui and "HP_QT_WIZARD_CANCEL_PASS" in gui, gui
      client.succeed("ss -ltn | grep -E '127.0.0.1:631|\\[::1\\]:631'")
      client.succeed("! ss -ltn | grep -E '0.0.0.0:631|\\*:631'")
      # CUPS lpstat returns 1 for an empty queue list; do not treat that expected state as a failed test.
      code, queues = client.execute("LC_ALL=C lpstat -v 2>&1")
      print("QUEUES_AFTER_DISCOVERY", code, queues)
      assert (code == 1 and "No destinations added." in queues) or (code == 0 and not queues.strip()), queues
      assert "hp:/net/" not in queues, queues
      print("HP_IPP_ONLY_NATIVE_PROBE_PASS")
    '';
  };
}
