{ config, lib, pkgs, ... }:
let tools = import ../packages/factory-tools.nix { inherit pkgs; };
in {
  options.ayusos.factoryReset.enableExperimentalRecovery = lib.mkEnableOption
    "ejecución experimental de recuperación, disponible solo en el entorno live";
  config = {
    environment.systemPackages = [ tools.backend tools.gui tools.desktop ];
    environment.etc."ayusos/experimental-factory-reset" = lib.mkIf config.ayusos.factoryReset.enableExperimentalRecovery { text = "development-only\n"; };
  };
}
