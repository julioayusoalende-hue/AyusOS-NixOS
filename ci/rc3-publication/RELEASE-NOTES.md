# AyusOS NixOS RC3 TESTING — experimental

**Candidata de pruebas, no estable.** Se acreditaron 40 de 42 comprobaciones nativas: KDE 21/22 y Xfce 19/20. En ambos escritorios se verificó la instalación de Bazar, su lanzador nativo y el catálogo, pero no se completó la validación gráfica de la instalación y desinstalación de una aplicación de prueba. No se afirma que estas dos pruebas hayan pasado. No se ha aprobado el canal de actualizaciones del sistema ni la migración automática desde RC2. Configuración de canal RC3 desactivada (`null`); la firma del manifiesto autentica exclusivamente los archivos de descarga.

## Novedades
- CUPS local y HPLIP libre sin plugin privativo; SANE y Skanlite (KDE) / Escáner de documentos (Xfce), probados con dispositivos virtuales.
- Thunderbird nativo con paquete oficial español; cliente SMB en Dolphin/Thunar validado contra carpeta autenticada sintética, sin servidor SMB ni GCC instalado por defecto.
- qBittorrent e ISO Image Writer Flatpak oficiales se descargan durante la instalación **en línea** de Calamares. Si las dos descargas terminan, funcionan en el primer arranque aun sin conexión; si falla Flathub quedan pendientes y se reintenta automáticamente. No están incluidos directamente en Live sin red. Se respeta la desinstalación voluntaria durante mantenimiento normal.
- Pruebas UEFI, LUKS2, Btrfs, segundo disco intacto, corte/interrupción y recuperación, escritorio, copias Restic y reinicio opcional. En recuperación de fábrica, conservar perfil mantiene archivos y UID/GID pero elimina cuentas creadas tras la instalación, que deben recrearse por un administrador con revisión de propiedad. El modo borrar no equivale a borrado físico seguro.

La validación se ha hecho en VM con las dos ISO exactas; no implica compatibilidad garantizada con todo hardware, BIOS, impresoras/escáneres físicos, NAS reales ni controladores propietarios NVIDIA. Recomendamos probar primero en VM, respaldar los datos y mantener RC2 disponible.

## Descargar desde GitHub
Cada ISO se distribuye en tres fragmentos. Descarga los tres de **la misma edición** y su archivo `.iso.sha256`.

Linux: en la carpeta de descarga, por ejemplo para KDE:
```sh
cat AyusOS-NixOS-RC3-TESTING-kde.iso.part-00 AyusOS-NixOS-RC3-TESTING-kde.iso.part-01 AyusOS-NixOS-RC3-TESTING-kde.iso.part-02 > AyusOS-NixOS-RC3-TESTING-kde.iso
sha256sum -c AyusOS-NixOS-RC3-TESTING-kde.iso.sha256
```
Windows (CMD): `copy /b parte-00+parte-01+parte-02 imagen.iso` con nombres completos equivalentes; en PowerShell `Get-FileHash imagen.iso -Algorithm SHA256` y compara la suma.

KDE SHA-256: `497b7fd306db19f91e0927ddb7fff6883002f70bf4e9c5d1cb95fe86d66627d8`.
Xfce SHA-256: `9750ed70cec5b22a09eaaccb780e21e16797964534d26f0f2ea71cc5f8ed46cc`.

Comprueba la firma del manifiesto de descarga con la clave pública AyusOS NixOS previamente conocida:
```sh
openssl dgst -sha256 -verify AyusOS-NixOS-PUBLIC-KEY.pem -signature MANIFEST.json.sig MANIFEST.json
```
La huella SHA-256 DER es `04a329d743c3a833f8e17495f1fb5563b351a679b8011810a35e026945f793d8`. El manifiesto de descarga firmado declara `approved:false`; no es un manifiesto de actualización.

Código fuente exacto, licencias y alcance de pruebas en los activos de esta candidata. [Ediciones estables y Wiki](https://julioayusoalende-hue.github.io/AyusOS-Linux/). [RC2 TESTING histórica](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/tag/RC2-TESTING).
