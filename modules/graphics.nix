{ config, lib, ... }:
let
  profile = config.ayusos.graphics;
  modern = profile == "nvidia-open";
in {
  options.ayusos.graphics = lib.mkOption {
    type = lib.types.enum [ "auto" "nvidia-open" "nvidia-580" ];
    default = "auto";
    description = "Detección del kernel y Mesa, NVIDIA Turing o posterior, o NVIDIA Maxwell/Pascal/Volta.";
  };

  config = lib.mkMerge [
    {
      hardware.graphics.enable = true;
      hardware.enableRedistributableFirmware = lib.mkDefault true;
    }
    (lib.mkIf (profile != "auto") {
      services.xserver.videoDrivers = [ "nvidia" ];
      hardware.nvidia = {
        branch = if modern then "production" else "legacy_580";
        open = modern;
        modesetting.enable = true;
      };
      # Keep the kernel/Mesa path selectable even if the vendor module fails.
      specialisation.graficos-libres.configuration = {
        ayusos.graphics = lib.mkForce "auto";
        boot.loader.grub.configurationName = "AyusOS - Graficos libres";
      };
    })
  ];
}
