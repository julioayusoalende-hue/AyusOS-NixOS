{ pkgs }:
assert pkgs.systemd.version == "262.2";
pkgs.testers.runNixOSTest {
  name = "rc4-bootstrap-systemd-conditions-diagnostic";
  nodes.machine = { pkgs, ... }: {
    systemd.services.ayusos-cleanup = {
      description = "DISPOSABLE cleanup sentinel only";
      serviceConfig.Type = "oneshot";
      script = ''
        touch /run/rc4-cleanup-ran
      '';
    };
    virtualisation.memorySize = 768;
  };
  testScript = ''
    import json
    journal = "/var/lib/ayusos/rc4-testing-bootstrap/transaction.json"
    hold = "/run/systemd/system/ayusos-cleanup.service.d/99-ayusos-rc4-bootstrap-hold.conf"
    other = "/run/systemd/system/ayusos-cleanup.service.d/98-other.conf"
    unit = "ayusos-cleanup.service"
    bus = "busctl --json=short get-property org.freedesktop.systemd1 /org/freedesktop/systemd1/unit/ayusos_2dcleanup_2eservice org.freedesktop.systemd1.Unit"
    machine.start()
    machine.wait_for_unit("multi-user.target")
    machine.succeed("systemctl --version | head -1 | grep -F '262.2'")
    machine.succeed("install -d -m 0755 /run/systemd/system/ayusos-cleanup.service.d; install -d -m 0700 /var/lib/ayusos/rc4-testing-bootstrap")
    def install(path: str, condition: str) -> None:
        machine.succeed(f"printf '%s\\n' '[Unit]' '{condition}' > {path}; chmod 0644 {path}; chown 0:0 {path}; systemctl daemon-reload; systemctl show {unit} -p LoadState -p DropInPaths -p Conditions")
    def typed() -> object:
        return json.loads(machine.succeed(bus + " Conditions"))
    def valid(value: object, path: str) -> bool:
        if path != hold or not isinstance(value, dict) or set(value) != {"type", "data"} or value["type"] != "a(sbbsi)" or not isinstance(value["data"], list):
            return False
        for row in value["data"]:
            if not isinstance(row, list) or len(row) != 5:
                return False
            if type(row[0]) is not str or type(row[1]) is not bool or type(row[2]) is not bool or type(row[3]) is not str or type(row[4]) is not int or row[4] not in (-1, 0, 1):
                return False
        matches = [r for r in value["data"] if r[0] == "ConditionPathExists" and r[3] == journal and r[1] is False and r[2] is True]
        return len(matches) == 1
    install(hold, "ConditionPathExists=!" + journal)
    actual = machine.succeed("systemctl show ayusos-cleanup.service -p LoadState -p DropInPaths -p Conditions")
    print("ACTUAL_SYSTEMCTL_SHOW", actual)
    assert "LoadState=loaded" in actual and hold in actual
    assert "ConditionPathExists" not in actual
    assert machine.succeed(f"stat -c '%u %a' {hold}").strip() == "0 644"
    doc = typed()
    print("ACTUAL_TYPED_CONDITIONS", json.dumps(doc))
    assert valid(doc, hold)
    machine.succeed(f"touch {journal}; systemctl start {unit}; test ! -e /run/rc4-cleanup-ran; systemctl show {unit} -p ConditionResult | grep -Fx ConditionResult=no")
    assert valid(typed(), hold)
    print("NATIVE_NEGATED_CONDITION_SKIP_PASS")
    machine.succeed(f"rm {journal}; systemctl start {unit}; test -e /run/rc4-cleanup-ran; systemctl show {unit} -p ConditionResult | grep -Fx ConditionResult=yes; rm /run/rc4-cleanup-ran")
    print("NATIVE_ABSENT_JOURNAL_RUN_PASS")
    install(hold, "ConditionPathExists=!/run/rc4-wrong-path")
    assert not valid(typed(), hold)
    install(hold, "ConditionPathExists=" + journal)
    assert not valid(typed(), hold)
    wrong = json.loads(machine.succeed(bus + " LoadState"))
    assert not valid(wrong, hold)
    machine.succeed(f"rm {hold}; systemctl daemon-reload")
    install(other, "ConditionPathExists=!" + journal)
    paths = machine.succeed(f"systemctl show {unit} -p DropInPaths --value")
    assert other in paths and hold not in paths
    assert not valid(typed(), other)
    print("NATIVE_TYPED_CONDITIONS_NEGATIVE_CASES_PASS")
    print("NATIVE_SYSTEMD_262_2_TYPED_HOLD_DIAGNOSTIC_PASS")
  '';
}
