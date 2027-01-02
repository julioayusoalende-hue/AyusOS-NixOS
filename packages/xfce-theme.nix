{ pkgs }:
pkgs.runCommand "ayusos-xfce-theme" {} ''
  mkdir -p $out/share/themes/AyusOS-Rolling/{gtk-3.0,xfwm4}
  cat > $out/share/themes/AyusOS-Rolling/gtk-3.0/gtk.css <<EOF
@import url("${pkgs.greybird}/share/themes/Greybird-dark/gtk-3.0/gtk.css");
@define-color theme_selected_bg_color #19b579;
@define-color selected_bg_color #19b579;
@define-color theme_selected_fg_color #fcfcfc;
@define-color selected_fg_color #fcfcfc;
@define-color link_color #59e3aa;
selection { background-color: #19b579; color: #fcfcfc; }
*:selected { background-color: #19b579; color: #fcfcfc; }
/* Only the native PulseAudio panel button; other apps and launchers stay unchanged. */
#pulseaudio-button image { -gtk-icon-transform: scale(0.6875); }
EOF
  cp -rL ${pkgs.greybird}/share/themes/Greybird-dark/xfwm4/. $out/share/themes/AyusOS-Rolling/xfwm4/
  chmod -R u+w $out
  cat >> $out/share/themes/AyusOS-Rolling/xfwm4/themerc <<EOF
active_text_color=#19b579
inactive_text_color=#a1a9b1
EOF
''
