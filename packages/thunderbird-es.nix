{ pkgs, spanishDefault ? true }:
let
  # Match the language-pack release to the exact Nixpkgs Thunderbird version.
  # A newer Thunderbird must never be blocked by an old language pack or force
  # an obsolete executable. Refresh this table when updating the RC's pin.
  hashes = {
    "162.0" = "sha256-ylxwobtc6BUGwEossUMZr916fmCtgdgV17tFGYO8jxM=";
  };
  version = pkgs.thunderbird.version;
  langpack = pkgs.fetchurl {
    url = "https://archive.mozilla.org/pub/thunderbird/releases/${version}/linux-x86_64/xpi/es-ES.xpi";
    hash = hashes.${version};
  };
  configured = pkgs.wrapThunderbird pkgs.thunderbird-unwrapped {
    extraPrefs = pkgs.lib.optionalString spanishDefault ''
      defaultPref("intl.locale.requested", "es-ES");
    '';
  };
in if !(builtins.hasAttr version hashes) then
  builtins.trace "AyusOS: falta validar la traducción es-ES para Thunderbird ${version}; se mantiene el cliente actualizado." pkgs.thunderbird
else configured.overrideAttrs (old: {
  buildCommand = old.buildCommand + ''
    install -Dm644 ${langpack} \
      "$out/lib/thunderbird/distribution/extensions/langpack-es-ES@thunderbird.mozilla.org.xpi"
  '';
  passthru = (old.passthru or {}) // { ayusosSpanishLangpack = langpack; };
})
