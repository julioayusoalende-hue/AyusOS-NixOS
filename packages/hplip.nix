{ pkgs }:
let
  # The exact pinned HPLIP source is tested with IPP-only discovery. Keep
  # proprietary plugins excluded, and require review if HPLIP changes.
  original = pkgs.hplip.override { withPlugin = false; withQt5 = true; };
in
assert original.version == "3.26.6";
original.overrideAttrs (old: {
  patches = (old.patches or []) ++ [ ./hplip-ipp-discovery.patch ];
  postPatch = (old.postPatch or "") + ''
    substituteInPlace base/avahi.py \
      --replace-fail "'avahi-browse', '-prt', service" "'${pkgs.lib.getExe' pkgs.avahi "avahi-browse"}', '-prt', service" \
      --replace-fail "'avahi-browse', '-kprt', '_printer._tcp'" "'${pkgs.lib.getExe' pkgs.avahi "avahi-browse"}', '-prt', '_printer._tcp'" \
      --replace-fail "'ip', '-j', '-4', 'route'" "'${pkgs.lib.getExe' pkgs.iproute2 "ip"}', '-j', '-4', 'route'"
  '';
})
