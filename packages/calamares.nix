{ pkgs, source }:
let python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in pkgs.calamares-nixos-extensions.overrideAttrs (old: {
  nativeBuildInputs = (old.nativeBuildInputs or []) ++ [ python pkgs.imagemagick ];
  postInstall = (old.postInstall or "") + ''
    mkdir -p "$out/share/locale/es/LC_MESSAGES"
    ${pkgs.gettext}/bin/msgfmt ${../installer/nixos-es.po} \
      -o "$out/share/locale/es/LC_MESSAGES/ayusos-installer.mo"
  '';
  postPatch = (old.postPatch or "") + ''
    ${python}/bin/python ${../installer/patch_backend.py} modules/nixos/main.py
    substituteInPlace modules/nixos/main.py \
      --replace-fail '@AYUSOS_LOCALE_DIR@' "$out/share/locale" \
      --replace-fail '@AYUSOS_EXTENSION_MODULE_DIR@' "$out/lib/calamares/modules/nixos"
    cp ${../installer/target.py} modules/nixos/ayusos_target.py
    substituteInPlace modules/nixos/ayusos_target.py \
      --replace-fail '@AYUSOS_PCI_IDS@' '${pkgs.hwdata}/share/hwdata/pci.ids'
    cp -r ${../installer/modules/ayusos-preflight} modules/ayusos-preflight
    cp -r ${../installer/modules/ayusos-factory} modules/ayusos-factory
    cp -r ${../installer/modules/ayusos-default-flatpaks} modules/ayusos-default-flatpaks
    chmod -R u+w modules
    substituteInPlace modules/ayusos-default-flatpaks/main.py \
      --replace-fail '@AYUSOS_TIMEOUT@' '${pkgs.coreutils}/bin/timeout' \
      --replace-fail '@AYUSOS_NIXOS_ENTER@' '${pkgs.nixos-enter}/bin/nixos-enter'
    substituteInPlace modules/nixos/main.py modules/ayusos-preflight/main.py modules/ayusos-factory/main.py \
      --replace-fail '@AYUSOS_PAYLOAD@' '${source}'
    PYTHONPATH=${../installer} ${python}/bin/python ${../installer/configure.py} .
    mkdir -p branding/ayusos
    cp ${../installer/branding/ayusos}/* branding/ayusos/
    cp ${../assets/quietud-de-jade/ayusos-logo.png} branding/ayusos/logo.png
    cp ${../assets/quietud-de-jade/oscuro.png} branding/ayusos/quietud.png
    pushd branding/ayusos
    for icon in libreoffice-writer gimp thunderbird okular atril; do
      cp -L "${pkgs.papirus-icon-theme}/share/icons/Papirus/64x64/apps/$icon.svg" .
    done
    # Fit the welcome slot without cropping the logo at smaller resolutions.
    fonts=${pkgs.dejavu_fonts}/share/fonts/truetype
    magick quietud.png -resize 1800x -gravity south -crop 1800x760+0+0 +repage \
      -gravity west \( logo.png -resize 280x280 \) -geometry +145+0 -composite \
      -font "$fonts/DejaVuSans-Bold.ttf" -fill white -pointsize 107 \
      -annotate +505-90 'Elige tu escritorio' \
      -font "$fonts/DejaVuSans.ttf" -pointsize 54 -fill '#dcffee' \
      -annotate +510+40 'Compara KDE Plasma y Xfce antes' \
      -annotate +510+112 'de instalar AyusOS en tu equipo.' \
      -strip PNG24:welcome.png
    popd
  '';
})
