{ config, lib, pkgs, ... }:
let
  managed = builtins.fromJSON (builtins.readFile ../config/managed-packages.json);
  optionalTools = { inherit (pkgs) tree jq ncdu ripgrep; };
  plasma = config.services.desktopManager.plasma6.enable;
  thunderbird = import ../packages/thunderbird-es.nix {
    inherit pkgs;
    spanishDefault = lib.hasPrefix "es_" config.i18n.defaultLocale;
  };
  media = if plasma then "org.kde.haruna.desktop" else "org.xfce.Parole.desktop";
  images = if plasma then "org.kde.gwenview.desktop" else "org.xfce.ristretto.desktop";
  archives = if plasma then "org.kde.ark.desktop" else "xarchiver.desktop";
in {
  # The installed system allows user-selected proprietary packages (e.g. NVIDIA).
  # The Live images restrict their closure separately in iso/default.nix.
  nixpkgs.config.allowUnfree = !(config.environment.etc ? "ayusos/live");
  nixpkgs.config.allowUnfreePredicate = pkg:
    let licenses = lib.toList (pkg.meta.license or []);
    in licenses != [] && lib.all (license: builtins.isAttrs license &&
      ((license.free or true) || (license.redistributable or false))) licenses;
  programs.chromium = {
    enable = true;
    # Initial preferences are consumed on Chromium's first run only, rather
    # than installed as a policy or written into existing user profiles.
    # Chromium 159's native Aguamarina swatch = RGB(38, 166, 154), TonalSpot.
    # SkColor is signed ARGB32 when stored as a preference (0xff26a69a).
    # color_scheme2 = 0 follows the system's light/dark appearance.
    initialPrefs = {
      browser.theme = {
        user_color2 = -14244198;
        color_variant2 = 1;
        color_scheme2 = 0;
      };
      extensions.theme.id = "user_color_theme_id";
    };
  };
  programs.gnome-disks.enable = true;
  services.udisks2.enable = true;
  environment.etc."xdg/fastfetch".source = ../assets/rolling/fastfetch;
  environment.systemPackages = with pkgs; [
    chromium libreoffice gimp
    ffmpeg-full
    htop btop fastfetch
    gst_all_1.gstreamer gst_all_1.gst-plugins-base
    gst_all_1.gst-plugins-good gst_all_1.gst-plugins-bad
    gst_all_1.gst-plugins-ugly gst_all_1.gst-libav
  ] ++ [ thunderbird ] ++ map (name: optionalTools.${name}) managed;
  # System defaults; users may subsequently choose another browser.
  xdg.mime.defaultApplications = {
    "text/html" = "chromium-browser.desktop";
    "x-scheme-handler/http" = "chromium-browser.desktop";
    "x-scheme-handler/https" = "chromium-browser.desktop";
    "x-scheme-handler/mailto" = "thunderbird.desktop";
    "application/pdf" = if plasma then "org.kde.okular.desktop" else "atril.desktop";
    "text/plain" = if plasma then "org.kde.kate.desktop" else "org.xfce.mousepad.desktop";
    "inode/directory" = if plasma then "org.kde.dolphin.desktop" else "thunar.desktop";
  } // lib.genAttrs [
    "video/mp4" "video/x-matroska" "video/webm" "video/mpeg" "video/quicktime"
    "audio/mpeg" "audio/flac" "audio/ogg" "audio/mp4" "audio/x-wav"
  ] (_: media) // lib.genAttrs [
    "image/png" "image/jpeg" "image/webp" "image/gif" "image/tiff" "image/bmp"
  ] (_: images) // lib.genAttrs [
    "application/zip" "application/x-tar" "application/x-compressed-tar"
    "application/x-7z-compressed" "application/x-xz-compressed-tar"
  ] (_: archives);
}
