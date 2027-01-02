# AyusOS NixOS 1.0 estable · KDE Plasma y Xfce

Primera versión estable basada en NixOS 26.11. Dos imágenes de instalación firmadas y un canal propio de actualizaciones declarativas, con comprobación diaria persistente y preparación de revisiones aprobadas, verificadas y compatibles. El reinicio es voluntario; el sistema conserva las generaciones anteriores para recuperación.

## Novedades

- Escritorio KDE Plasma o Xfce en español, panel inferior unificado, fondos y avatares AyusOS y preferencias reversibles.
- Actualizador gráfico: aviso y comprobación manual, aceptación y cancelación, autenticación real, preparación sin reinicio forzado, confirmación tras el arranque y protección de las generaciones durante la limpieza.
- CUPS local, HPLIP libre, descubrimiento de impresoras en red mediante DNS-SD/mDNS e IPP, y configuración manual por IP. Acceso SMB como cliente, sin desactivar el cortafuegos.
- Chromium, Thunderbird en español, LibreOffice, GIMP, escáner, Bazar y Flatpak. Instalación UEFI con Calamares, Btrfs y opción de cifrado LUKS2.

## Descargar y verificar

El manifiesto firmado `MANIFEST.json` identifica exactamente las imágenes originales, sus partes, el código fuente y los resultados de validación. Comprueba con la clave pública original:

```bash
openssl dgst -sha256 -verify AyusOS-NixOS-PUBLIC-KEY.pem -signature MANIFEST.json.sig MANIFEST.json
```

En GitHub descarga las tres partes de tu escritorio y la suma correspondiente. Por ejemplo, para KDE:

```bash
cat AyusOS-NixOS-1.0-STABLE-kde.iso.part-{00,01,02} > AyusOS-NixOS-1.0-STABLE-kde.iso
sha256sum -c AyusOS-NixOS-1.0-STABLE-kde.iso.sha256
```

Para Xfce, sustituye `kde` por `xfce`. Verifica también el SHA-256 completo de la ISO contra el manifiesto firmado. No utilices imágenes cuya verificación falle.

## Alcance de las pruebas

Las imágenes exactas de esta versión superaron la prueba nativa de actualización gráfica en KDE y Xfce: instalación cifrada UEFI, autenticación, aceptación/cancelación, reinicio voluntario, confirmación, preferencias e integridad del segundo disco. Las pruebas del motor de actualización, red e impresión virtual y aplicaciones se realizaron sobre el código previo, cuyas rutas no cambiaron al habilitar el envoltorio estándar de autenticación. Consulta QA-SUMMARY.json para distinguir ambos conjuntos de evidencia.

Pruebas con máquinas virtuales: no se certifica cada GPU, impresora o escáner real. La animación KDE con GPU acelerada queda pendiente de prueba física. No se ofrece migración automática validada desde RC4: haz copia de seguridad y usa una instalación nueva. La actualización mayor automática y la publicación autónoma con firma independiente permanecen pendientes de validación operativa; las actualizaciones ordinarias firmadas del canal están separadas de esos mecanismos.

Web oficial: https://julioayusoalende-hue.github.io/AyusOS-Linux/
