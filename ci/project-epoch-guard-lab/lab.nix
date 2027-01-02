# Disposable native guard test on frozen 1.0-STABLE maintenance module.
# No production key, channel access or actual installed machine is used.
let
  flake = builtins.getFlake (toString ../..);
  pkgs = import flake.inputs.nixpkgs { system = "x86_64-linux"; };
in pkgs.testers.runNixOSTest {
  name = "ayusos-legacy-project-epoch-guard";
  nodes.client = { lib, ... }: {
    imports = [ ../../modules/maintenance.nix ];
    system.stateVersion = "26.11";
    environment.etc."ayusos/release-identity.json".text =
      builtins.toJSON (builtins.fromJSON (builtins.readFile ../../config/release-identity.json));
    environment.systemPackages = [ pkgs.python3 pkgs.nix pkgs.iproute2 ];
    ayusos.maintenance.enable = true;
    systemd.timers.ayusos-bazaar.enable = false;
    systemd.timers.ayusos-default-flatpaks.enable = false;
    systemd.timers.ayusos-stable-update.enable = false;
    systemd.timers.ayusos-cleanup.enable = false;
    virtualisation.memorySize = 2048;
  };
  testScript = ''
    import shlex
    client.start()
    client.wait_for_unit("multi-user.target")
    client.succeed("ip -4 route del default || true; ip -6 route del default || true")
    client.fail("ip -4 route | grep -q '^default '")
    client.fail("ip -6 route | grep -q '^default '")
    client.succeed("test -x /run/current-system/sw/bin/ayusos-stable-update")
    client.succeed("test -L /run/booted-system; test -d /var/lib/ayusos; test -d /nix/var/nix/gcroots")
    booted = client.succeed("readlink -f /run/booted-system").strip()
    assert booted.startswith("/nix/store/")
    # VM boot closure supplies a real selected/profile link, never a fake store directory.
    client.succeed("test -L /nix/var/nix/profiles/system || nix-env --profile /nix/var/nix/profiles/system --set " + shlex.quote(booted))
    assert client.succeed("readlink -f /nix/var/nix/profiles/system").strip() == booted
    client.succeed("install -d -m755 /etc/nixos && printf '%s\\n' 'lab-unmodified' >/etc/nixos/guard-lab")
    hold = "/var/lib/ayusos/stable-protected.json"
    previous = "/nix/var/nix/gcroots/ayusos-stable-1.0-STABLE-previous"
    candidate = "/nix/var/nix/gcroots/ayusos-stable-1.0-STABLE-candidate"
    client.succeed(f"test ! -e {hold}; test ! -L {previous}; test ! -L {candidate}")
    client.succeed("umask 077; printf '%s\\n' '{\"schema\":\"project-epoch-v1\",\"lab\":true}' >" + hold)
    client.succeed(f"ln -s {shlex.quote(booted)} {previous}; ln -s {shlex.quote(booted)} {candidate}")
    def snapshot():
        return client.succeed(f"sha256sum {hold} /etc/nixos/guard-lab; readlink {previous} {candidate} /run/booted-system /nix/var/nix/profiles/system; ls -l /nix/var/nix/profiles/system-*-link")
    before = snapshot()
    # Protected marker is unknown to legacy coordinator, which must fail closed.
    for args in ["--check-only", "", "--apply " + "a"*64, "--recover-orphan", "--confirm-booted", "--restore-rollback"]:
        code, output = client.execute("LC_ALL=C ayusos-stable-update " + args + " 2>&1")
        print("LEGACY_PROTECTED_REFUSAL", args, code, output)
        assert code != 0 and "Falta prueba de configuraci" in output, output
        assert snapshot() == before
    # The boot recovery service is allowed to be a no-op, not delete the marker.
    client.succeed("ayusos-stable-update --recover")
    assert snapshot() == before
    print("LEGACY_RECOVER_PRESERVES_PROJECT_HOLD")
    # Use a real dead-store sentinel. GC should NOT collect it while the marker,
    # dangling marker or either legacy root exists.
    client.succeed("printf 'ayusos isolated guard sentinel %s\\n' \"$(cat /proc/sys/kernel/random/boot_id)\" >/tmp/guard-sentinel")
    sentinel = client.succeed("nix-store --add /tmp/guard-sentinel").strip()
    assert sentinel.startswith("/nix/store/")
    client.succeed("nix-store --gc --print-dead 2>/dev/null | grep -Fx " + shlex.quote(sentinel))
    def cleanup_guard(label):
        client.succeed("systemctl start ayusos-cleanup.service")
        client.succeed("test -f " + shlex.quote(sentinel))
        client.succeed("nix-store --gc --print-dead 2>/dev/null | grep -Fx " + shlex.quote(sentinel))
        print("LEGACY_CLEANUP_REFUSAL", label)
    cleanup_guard("project-marker-and-roots")
    assert snapshot() == before
    # Test marker-only, dangling marker, and each individually surviving GC root.
    client.succeed(f"rm {previous} {candidate}")
    cleanup_guard("project-marker-only")
    client.succeed(f"mv {hold} /var/lib/ayusos/project-guard-marker.lab; ln -s /nonexistent-lab-marker {hold}")
    cleanup_guard("dangling-project-marker")
    client.succeed(f"rm {hold}; ln -s {shlex.quote(booted)} {previous}")
    cleanup_guard("previous-root-only")
    client.succeed(f"rm {previous}; ln -s {shlex.quote(booted)} {candidate}")
    cleanup_guard("candidate-root-only")
    client.succeed(f"rm {candidate}; mv /var/lib/ayusos/project-guard-marker.lab {hold}")
    print("LEGACY_NATIVE_PROJECT_GUARDS_PASS")
  '';
}
