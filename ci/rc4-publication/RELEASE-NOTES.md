# AyusOS NixOS RC4 TESTING · KDE Plasma y Xfce

**Candidata experimental, no estable.** Publicamos las dos imágenes originales del código exacto [53ce7e0](https://github.com/julioayusoalende-hue/AyusOS-NixOS/tree/53ce7e0708052729b4689f26026750c5a652d9e9), compiladas en el [run 52937980335](https://github.com/julioayusoalende-hue/AyusOS-NixOS/actions/runs/52937980335). Los archivos de descarga llevan RC4-TESTING, pero mantienen su identidad interna RC4-DEVELOPMENT: no se ha reconstruido ni alterado ningún byte de los originales. Se han verificado **19 de 20 comprobaciones dirigidas de RC4** (10/11 KDE, 9/9 Xfce). La cifra se refiere a esta validación enfocada, no a una certificación estable ni a repetir todas las pruebas de RC3.

## Novedades y comprobaciones
- Avatares AyusOS Rolling (predeterminado para cuentas nuevas), Hacker y Blasón. Selección en la galería real de Plasma y servicio de cuentas en Xfce, conservada tras reiniciar. No se sobrescriben las elecciones personales.
- HP Device Manager abre desde el lanzador nativo en ambos escritorios; HPLIP libre con Qt5, sin plugin privativo. No se probó una impresora física.
- Plasma: panel inferior con las miniaplicaciones flotantes y el panel no flotante; se verificó la configuración personalizada después de reiniciar. Magic Lamp configurado a 100 ms y comprobado en su ventana nativa. **Queda pendiente comprobar su efecto activo con GPU acelerada:** el compositor de la VM devolvió falso; no afirmamos que se haya validado la animación activa en hardware real.
- Bazar: instalación y retirada reales por GUI de una aplicación de prueba de Flathub en KDE y Xfce, verificación explícita de ausencia posterior en Flatpak de usuario y sistema, y botón Instalar nuevamente visible. No se limita a probar el catálogo.
- Instalación real Calamares **con Internet**, UEFI/LUKS2/Btrfs, segundo disco intacto; primer arranque instalado sin red. qBittorrent e ISO Image Writer firmados provisionados durante la instalación en línea y abiertos posteriormente sin conexión. No están incorporados a Live offline.
- Se mantiene la edición NixOS 26.11 y la configuración experimental. **No se ha aprobado** ningún canal de actualizaciones ni migración automática desde RC1/RC2/RC3: el canal de sistema sigue desactivado (`null`), y la firma autentica sólo las descargas.

La validación se ha realizado en VM, no en hardware físico. No garantiza GPU, BIOS, impresoras, escáneres físicos ni otros periféricos. Prueba primero en VM nueva y conserva copia de seguridad. Las RC3 TESTING, RC2 TESTING y RC1 TESTING permanecen disponibles como históricas; Debian y Rolling estables no cambian.

## Descargar desde GitHub
Cada ISO se distribuye en tres fragmentos. Descarga los tres de **la misma edición** y el `.iso.sha256` correspondiente. Por ejemplo, KDE:
```sh
cat AyusOS-NixOS-RC4-TESTING-kde.iso.part-00 AyusOS-NixOS-RC4-TESTING-kde.iso.part-01 AyusOS-NixOS-RC4-TESTING-kde.iso.part-02 > AyusOS-NixOS-RC4-TESTING-kde.iso
sha256sum -c AyusOS-NixOS-RC4-TESTING-kde.iso.sha256
```
Windows (CMD): `copy /b parte-00+parte-01+parte-02 imagen.iso` usando los nombres completos. En PowerShell `Get-FileHash imagen.iso -Algorithm SHA256`.

KDE · 5.353.463.808 bytes · SHA-256 `d213c6aada34f6d93575d9a84cde1e5075f0308bb82e9772d11a0f93d51ac3a2`.
Xfce · 4.538.419.200 bytes · SHA-256 `f988371e9196e26f4b4d8b3eba342aacc6519be70ed7fec197a47102c3a23dff`.

Comprueba la firma del manifiesto con la clave pública AyusOS NixOS previamente conocida:
```sh
sha256sum AyusOS-NixOS-PUBLIC-KEY.pem
openssl dgst -sha256 -verify AyusOS-NixOS-PUBLIC-KEY.pem -signature MANIFEST.json.sig MANIFEST.json
```
Huella SHA-256 PEM `f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c`; DER `04a329d743c3a833f8e17495f1fb5563b351a679b8011810a35e026945f793d8`. El manifiesto declara `approved:false`: autentica las descargas, no autoriza actualizar el sistema.

Los activos incluyen código fuente exacto, licencias y alcance de las pruebas. [Web y Wiki](https://julioayusoalende-hue.github.io/AyusOS-Linux/) · [RC3 histórica](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/tag/RC3-TESTING).
