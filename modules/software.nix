{ lib, pkgs, ... }: {
  # Chrome is explicitly part of the AyusOS desktop selection.
  nixpkgs.config.allowUnfree = true;
  programs.chromium.enable = true;
  environment.etc."xdg/fastfetch".source = ../assets/rolling/fastfetch;
  environment.systemPackages = with pkgs; [
    google-chrome libreoffice gimp kdePackages.okular haruna
    thunderbird ffmpeg-full
    htop btop fastfetch
    gst_all_1.gstreamer gst_all_1.gst-plugins-base
    gst_all_1.gst-plugins-good gst_all_1.gst-plugins-bad
    gst_all_1.gst-plugins-ugly gst_all_1.gst-libav
  ];
  # System defaults; users may subsequently choose another browser.
  xdg.mime.defaultApplications = {
    "text/html" = "google-chrome.desktop";
    "x-scheme-handler/http" = "google-chrome.desktop";
    "x-scheme-handler/https" = "google-chrome.desktop";
    "application/pdf" = "org.kde.okular.desktop";
    "x-scheme-handler/mailto" = "thunderbird.desktop";
    "video/mp4" = "org.kde.haruna.desktop";
    "video/x-matroska" = "org.kde.haruna.desktop";
    "video/webm" = "org.kde.haruna.desktop";
    "audio/mpeg" = "org.kde.haruna.desktop";
    "audio/flac" = "org.kde.haruna.desktop";
    "audio/ogg" = "org.kde.haruna.desktop";
  };
}
