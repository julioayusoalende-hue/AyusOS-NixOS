# Licencias y procedencia de material de terceros

La licencia de este repositorio se refiere al código original de AyusOS NixOS:
[GNU GPL versión 3, exclusivamente](LICENSE). No cambia ni sustituye las
licencias de software, marcas, fuentes o recursos gráficos de terceros.

## Material incluido directamente

- **AyusOS Rolling**: los recursos importados de `assets/rolling/` conservan
  la [GPLv3 heredada](assets/rolling/LICENSE), sus avisos particulares y la
  [procedencia documentada](assets/rolling/provenance.json), incluida la revisión
  `6d7bc2bca9853e6e12ddb8a7044e02a10aaae9a0` de AyusOS-Linux. El archivo de
  procedencia identifica cada fichero importado y sus hashes. Las marcas y los
  nombres de aplicaciones no implican respaldo de los titulares.
- **Esquemas de colores KDE**: `assets/rolling/AyusOSRolling.colors` y
  `assets/rolling/look-and-feel/org.ayusos.rolling.desktop/contents/colors`
  conservan sus avisos SPDX de los autores originales y la licencia
  **LGPL-2.0-or-later**. [Texto completo](LICENSES/LGPL-2.0-or-later.txt).
- **Paquete Look and Feel**: su `metadata.json` declara
  **GPL-2.0-or-later**. [Texto completo](LICENSES/GPL-2.0-or-later.txt).
  La licencia LGPL específica de los esquemas de color no queda sustituida.
- **Quietud de Jade**: originales SVG, PNG y logotipo con
  [procedencia documentada](assets/quietud-de-jade/provenance.json). La licencia
  del código no presupone una licencia adicional para las imágenes ni las marcas.
- **Icono de Bazaar**: SVG original de Tobias Bernard, basado en la plantilla
  Adwaita del GNOME Design Team, **CC BY-SA 4.0**. Se conserva el fichero de
  edición junto con el icono exportado; [fuentes, atribución, licencia y hashes](assets/bazaar-panel/README.md).

## Adaptaciones de paquetes durante la construcción

Los paquetes siguientes se obtienen mediante Nixpkgs de la revisión fijada en
[`flake.lock`](flake.lock). Se conservan las licencias y avisos originales de
sus respectivas fuentes. Las recetas y modificaciones locales se encuentran en
`packages/`, `iso/`, `modules/` e `installer/`:

| Paquete / procedencia | Licencia declarada en Nixpkgs fijado | Adaptación local |
| --- | --- | --- |
| [Papirus](https://github.com/PapirusDevelopmentTeam/papirus-icon-theme), 20260801 | GPL-3.0-only | Alias de tema y algunos iconos de Calamares |
| [Greybird](https://github.com/shimmerproject/Greybird), 3.23.4 | GPL-2.0-or-later | Tema Xfce e importación de CSS |
| [KDE Plasma](https://invent.kde.org/plasma/plasma-desktop) y Breeze | Licencias individuales de KDE | Tema y apariencia de escritorio, sin sustituir sus avisos originales |
| [Calamares](https://github.com/calamares/calamares), 3.4.2 | GPL-3.0-or-later, BSD-2-Clause, CC0-1.0 | Parches y traducciones en `iso/` |
| [Calamares NixOS extensions](https://github.com/NixOS/calamares-nixos-extensions), 0.3.23 | MIT; activos CC-BY-4.0 y CC-BY-SA-4.0 | Extensiones, traducciones y configuración del instalador |
| [Chromium](https://www.chromium.org/) | BSD-3-Clause; dependencias con licencias individuales | Navegador libre predeterminado; no se incluye Google Chrome ni Widevine |
| [Thunderbird](https://www.thunderbird.net/) y [traducción oficial es-ES 162.0](https://archive.mozilla.org/pub/thunderbird/releases/162.0/linux-x86_64/xpi/es-ES.xpi) | MPL-2.0 de Thunderbird; se conservan los avisos de localización | XPI oficial íntegro (hash fijado), preferencia inicial sin bloqueo; sin desactivar firmas |
| [HPLIP](https://developers.hp.com/hp-linux-imaging-and-printing) | MIT, BSD-2-Clause, GPL-2.0-or-later | Solo controlador libre, sin plugin privativo |

La GPLv3 se puede consultar en [LICENSE](LICENSE); los textos GPLv2 y LGPLv2
se incluyen en `LICENSES/` a partir de GNU y SPDX, respectivamente. Para las
licencias de componentes adicionales, incluidos los paquetes no modificados,
consulta las fuentes exactas de [Nixpkgs](https://github.com/NixOS/nixpkgs)
fijadas en `flake.lock` y los avisos de cada proyecto. Esta lista de adaptaciones
no sustituye la licencia de cada componente ni la obligación de ofrecer código
fuente correspondiente en una distribución binaria.

El perfil live excluye paquetes con licencia no redistribuible, permite
firmware redistribuible y utiliza gráficos automáticos libres. Los usuarios
pueden elegir otros navegadores o controladores de sus proveedores después de
instalar. No se incluyen credenciales privadas de firma ni datos de usuario.
