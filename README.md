# AyusOS · NixOS

<a href="https://sourceforge.net/projects/ayusos-linux/"><img align="right" width="125" src="https://b.sf-syn.com/badge_img/4175748/oss-users-love-us-white" alt="SourceForge · Users Love Us · AyusOS Linux"></a>

Distribución en desarrollo basada en **NixOS 26.11**, con KDE Plasma y Xfce,
instalador **Calamares**, Btrfs y configuración declarativa. Niri queda aparcado.

**RC4 TESTING publicada (experimental, no estable).** [Descarga KDE Plasma o Xfce y sus sumas SHA-256 en GitHub](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/tag/RC4-TESTING). Las dos ISO originales del [código verificado](https://github.com/julioayusoalende-hue/AyusOS-NixOS/tree/53ce7e0708052729b4689f26026750c5a652d9e9) acreditan **19 de 20 comprobaciones dirigidas de RC4 en máquinas virtuales UEFI** (10/11 KDE y 9/9 Xfce), sin reconstrucción. Instalación/retirada de una app en Bazar y apertura de HP Device Manager verificados por GUI en ambos escritorios. Configuración de Magic Lamp a 100 ms verificada; queda por comprobar su efecto activo con GPU acelerada. La cifra no equivale a repetir toda la validación de RC3.

**ISO completas en SourceForge (RC4 TESTING, verificadas):** [KDE Plasma](https://downloads.sourceforge.net/project/ayusos-linux/nixos/testing/RC4/AyusOS-NixOS-RC4-TESTING-kde.iso) · [SHA-256 KDE](https://downloads.sourceforge.net/project/ayusos-linux/nixos/testing/RC4/AyusOS-NixOS-RC4-TESTING-kde.iso.sha256) · [Xfce](https://downloads.sourceforge.net/project/ayusos-linux/nixos/testing/RC4/AyusOS-NixOS-RC4-TESTING-xfce.iso) · [SHA-256 Xfce](https://downloads.sourceforge.net/project/ayusos-linux/nixos/testing/RC4/AyusOS-NixOS-RC4-TESTING-xfce.iso.sha256).

Las dos ISO completas de SourceForge se han descargado de nuevo y comparado íntegramente con las imágenes originales verificadas mediante tamaño y SHA-256. El manifiesto y su firma oficial coinciden con GitHub ([registro de verificación pública](https://github.com/julioayusoalende-hue/AyusOS-Linux/actions/runs/53032499734)). La descarga estable predeterminada no se ha cambiado.

**Verificación de autenticidad:** descarga el [manifiesto](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/download/RC4-TESTING/MANIFEST.json), [su firma](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/download/RC4-TESTING/MANIFEST.json.sig) y la [clave pública](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/download/RC4-TESTING/AyusOS-NixOS-PUBLIC-KEY.pem). Comprueba que `sha256sum AyusOS-NixOS-PUBLIC-KEY.pem` devuelve `f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c` (misma huella que la clave RC2), y verifica con `openssl dgst -sha256 -verify AyusOS-NixOS-PUBLIC-KEY.pem -signature MANIFEST.json.sig MANIFEST.json`. Comprueba la ISO contra el manifiesto. El manifiesto declara `approved:false`, autentica las descargas y no autoriza actualizar el sistema. RC4 lleva el canal desactivado (`null`); no hay migración automática validada desde RC1, RC2 o RC3.

**Novedades RC4:** avatares Rolling, Hacker y Blasón; Rolling predeterminado para cuentas nuevas, sin sobrescribir preferencias. HP Device Manager libre, panel Plasma no flotante con miniaplicaciones flotantes y Bazar con transacciones nativas verificadas. Conserva CUPS, escáner SANE con Skanlite KDE o Escáner de documentos Xfce, Thunderbird en español, acceso SMB cliente en Dolphin y Thunar. Instalación Calamares requiere Internet; qBittorrent e ISO Image Writer Flatpak se provisionan en línea, con reintento de pendientes. Tras instalar ambas apps se probaron offline. No están incorporadas a Live offline. GCC/G++ bajo demanda.

Las [RC3 TESTING](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/tag/RC3-TESTING), [RC2 TESTING](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/tag/RC2-TESTING) y [RC1 TESTING](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/tag/RC1-TESTING) permanecen históricas. RC4 no sustituye a Debian ni Rolling estables. Recomendamos una VM nueva. No se garantiza hardware físico, BIOS, impresoras, escáneres físicos, NAS reales ni NVIDIA privativo.

[Web oficial](https://julioayusoalende-hue.github.io/AyusOS-Linux/) · [Wiki](https://github.com/julioayusoalende-hue/AyusOS-Linux/wiki)

| KDE Plasma | Xfce |
| --- | --- |
| ![Dolphin en Plasma](installer/branding/ayusos/kde.png) | ![Thunar en Xfce](installer/branding/ayusos/xfce.png) |

El proyecto incluye recetas para construir ambas imágenes, módulos de sistema,
adaptación de Calamares, pruebas y un workflow de compilación.

## Escritorio y aplicaciones

| Tarea | KDE Plasma | Xfce |
| --- | --- | --- |
| Iniciar sesión | SDDM | LightDM con interfaz GTK |
| Leer PDF | Okular | Atril |
| Reproducir audio y vídeo | Haruna | Parole |
| Ver imágenes | Gwenview | Ristretto |
| Editar texto | Kate | Mousepad |
| Gestionar archivos | Dolphin | Thunar |
| Comprimir y extraer | Ark | Xarchiver con el complemento de Thunar |
| Usar la terminal | Konsole | Terminal de Xfce |

Ambos perfiles incluyen Discos de GNOME (`gnome-disks`), LibreOffice, GIMP, Thunderbird y
**Chromium como navegador predeterminado**, sin Google Chrome ni Widevine
preinstalados. Puedes instalar otros navegadores tras la instalación. FFmpeg y los plugins de
GStreamer amplían el soporte multimedia. No se garantiza cualquier archivo,
servicio con DRM o dispositivo sin probarlo.

**Bazaar** es la tienda Flatpak de KDE y Xfce. En español aparece como **Bazar**. KDE excluye Discover y Xfce prescinde de GNOME Software. Tras instalar
AyusOS, el sistema inicia la descarga desde Flathub en segundo plano para todos
los usuarios. En RC2, ambos escritorios muestran el lanzador desde el primer inicio y explican el estado si aún no está instalado. Hace falta
conexión a Internet y espacio para las bibliotecas y extensiones compartidas.
La sesión live no descarga Bazaar.

Si la descarga falla, el servicio vuelve a intentarlo cada cinco minutos.
Se puede consultar con `journalctl -u ayusos-bazaar.service`. Tras la primera
instalación correcta se respeta la desinstalación manual. Para recuperarlo,
ejecuta `flatpak install --system flathub io.github.kolunmi.Bazaar`.

AyusOS actualiza los Flatpak del sistema y del usuario, y limpia los
runtimes sin uso automáticamente. No se borran aplicaciones ni datos personales
como parte de esa limpieza.

Ambas ediciones incluyen `htop`, `btop` y `fastfetch`. Fastfetch usa la plantilla
y el logo de AyusOS Rolling en `/etc/xdg/fastfetch`. La configuración del usuario
tiene prioridad. Plasma se instala sin la suite KDE PIM y conserva Thunderbird.

Calamares muestra capturas de Dolphin y Thunar al elegir escritorio. Durante
la instalación, los indicadores inferiores permiten cambiar de consejo.

## Identidad visual

- Fondo predeterminado: **Quietud de Jade**, claro y oscuro, SVG originales y
  PNG renderizados directamente a **3840 × 2160**, sin ampliar un raster menor.
- Colección: 13 parejas, incluida Cumbre de Jade y los originales de Rolling.
- Resaltado: **RGB 25,181,121 / #19b579**.
- KDE conserva el esquema AyusOSRolling y el tema global. RC2 incorpora panel inferior centrado de 44 px, animaciones ajustadas y preferencias iniciales de Dolphin. Chromium usa Aguamarina inicialmente.
- Xfce adapta Greybird-dark a los mismos colores e iconos AyusOS · Papirus Teal. RC2 dispone de un panel inferior único de 44 px, los mismos siete accesos equivalentes, indicadores compactos y un separador nativo para centrar el grupo inicial. La posición puede variar si cambian los indicadores; los perfiles existentes conservan sus ajustes.
- SDDM y LightDM usan Quietud de Jade oscuro. La adaptación de Xfce cubre GTK 3;
  GTK 4/libadwaita y el acabado completo necesitan pruebas gráficas.

Los recursos de Rolling y su procedencia están en `assets/rolling/provenance.json`.
La nueva pareja tiene fuentes SVG y metadatos en `assets/quietud-de-jade`.
Para regenerarla: instalar `CairoSVG==2.9.1` y ejecutar
`python scripts/render_wallpapers.py`.

## Instalación y mantenimiento

Calamares permite seleccionar KDE o Xfce desde cualquiera de las dos imágenes.
Esta edición requiere **UEFI y Btrfs**. Crea subvolúmenes separados para
raíz, `/home`, `/nix`, registros, caché y el punto de fábrica. Ofrece LUKS2.
La instalación es en línea y requiere conexión a los cachés de Nix.

La antigua RC2 usa un canal HTTPS firmado separado, con clave pública fijada y comprobación diaria persistente. Solo prepara automáticamente actualizaciones aprobadas y compatibles con la revisión permitida, en alimentación de red. No activa servicios ni fuerza el reinicio; una notificación permite posponerlo o reiniciar. El aviso inicial firmado no aprueba ninguna actualización. RC1 conserva su canal y comportamiento anteriores. RC3 y RC4 mantienen desactivado el canal de sistema (no hay aprobación de actualización); Flatpak mantiene sus propios temporizadores.

Incluye limpieza de generaciones, scrub, instantáneas y copias cifradas con Restic. **Las copias externas necesitan un destino confirmado, UUID y credenciales reales; no están activas sin configurarlos.** El canal no distribuye módulos ni servicios arbitrarios. Los saltos de rama mayor y la migración entre candidatas precisan un mecanismo firmado probado por separado.

[Detalles del mantenimiento y copias](docs/MAINTENANCE.md).

## Restablecimiento de fábrica

Calamares guarda el estado inicial tras configurar las cuentas. El punto de
fábrica es independiente de las instantáneas de mantenimiento y tiene un GC root
que protege la generación original.

La interfaz ofrece:

1. Restaurar el sistema conservando **los archivos de las carpetas personales**, incluidos documentos, preferencias y datos que se encuentren en ellas. La restauración vuelve a las cuentas iniciales: las cuentas añadidas después de instalar pueden dejar de existir, aunque sus archivos, propietarios y permisos se conservan. Se necesita recuperar el acceso de esas cuentas. Haz copia externa antes de restaurar.
2. Restaurar también las carpetas personales a su estado inicial, eliminando
   los datos añadidos desde la instalación.

La operación se realiza desde el USB, sobre la instalación desmontada.
La recuperación experimental requiere habilitación explícita. Si se interrumpe
el proceso, systemd vuelve a iniciarlo. Después de un apagado, el USB puede
continuar con `ayusos.resume=UUID`. Consulta la guía antes de utilizarlo.
Los dos perfiles RC2 superaron ensayos de recuperación con Btrfs real en máquinas virtuales, incluyendo un corte controlado y protección de un segundo disco. Borrar archivos mediante recuperación no equivale a un borrado seguro; no sustituye a una copia externa.
[Diseño y matriz de validación](docs/FACTORY-RESET.md).

## Arranque

Las instalaciones nuevas en UEFI usan GRUB con Quietud de Jade y un menú de generaciones anteriores.
El USB ofrece un menú GRUB con Quietud de Jade en UEFI y un menú ISOLINUX
en BIOS heredada. El instalador requiere UEFI.

## Gráficos NVIDIA

La ISO arranca con detección del kernel, firmware redistribuible
y Mesa. En NVIDIA esto permite usar Nouveau cuando el modelo está soportado.
Si el USB se queda en negro, prueba «No modesetting» en las opciones de arranque.
Esta opción de diagnóstico puede impedir la aceleración o el inicio de Wayland.

Calamares consulta los dispositivos PCI y la base de datos de hwdata durante la
instalación. Guarda el perfil seleccionado en `/etc/nixos/ayusos-profile.nix`.
Con una NVIDIA secundaria y una Intel o AMD principal configura PRIME y añade
`nvidia-offload`. Los cambios de hardware posteriores requieren revisar el perfil.

- Turing y posteriores usan `ayusos.graphics = "nvidia-open";` para el módulo
  de kernel abierto y el espacio de usuario de NVIDIA.
- Maxwell, Pascal y Volta usan `ayusos.graphics = "nvidia-580";` para la rama 580.
- Para otras GPU o si hay dudas, conserva `ayusos.graphics = "auto";`.
  Las combinaciones ambiguas conservan los gráficos libres.

Ejecuta `sudo nixos-rebuild boot --flake /etc/nixos#ayusos` y reinicia. Ambos
perfiles NVIDIA añaden una entrada de GRUB para volver a los gráficos libres.
Para volver de forma permanente, elimina la opción y reconstruye el sistema.
No hay garantía de aceleración ni de salida gráfica en todos los modelos.

## Construir

```sh
nix flake check --print-build-logs
nix build .#iso-kde --print-build-logs
# o
nix build .#iso-xfce --print-build-logs
```

[Requisitos, imágenes y validación](docs/BUILD.md).
[Guía del sobremesa CachyOS](docs/CACHYOS-BUILDER.md).
La compilación manual del workflow de GitHub genera las dos ISO y sus sumas
como artefactos; no publica versiones automáticamente.

## Reutilizar módulos

El flake exporta `nixosModules.kde`, `nixosModules.xfce` y
`nixosModules.maintenance`. Importar un solo escritorio. La configuración de
hardware, discos, usuarios y `system.stateVersion` corresponde a cada equipo.
Cada módulo activa su gestor de acceso. En una instalación existente, desactiva
el gestor anterior antes de reconstruir el sistema.

`homeManagerModules.niri` es un borrador independiente: no importarlo en KDE o
Xfce. Las nuevas ISO son x86_64; no hay soporte ARM validado.

## Licencia y material de terceros

El código original de AyusOS NixOS, desarrollado por Julio Ayuso y colaboradores,
se publica bajo la [Licencia Pública General de GNU, versión 3 (GPL-3.0-only)](LICENSE).

Las dependencias, el firmware redistribuible, las traducciones y demás material de
terceros conservan sus licencias originales. La licencia del código propio no
modifica esas condiciones. Los recursos heredados de AyusOS Rolling conservan
su [licencia](assets/rolling/LICENSE) y [procedencia documentada](assets/rolling/provenance.json).
Los fondos y el logotipo de Quietud de Jade tienen su
[procedencia documentada](assets/quietud-de-jade/provenance.json); la licencia del
código no presume ni amplía la licencia de esos elementos gráficos.

La ISO utiliza software de Nixpkgs de la revisión fijada en `flake.lock`;
consulte los metadatos de licencia y fuentes correspondientes de cada paquete. Consulta también los [avisos de terceros](THIRD_PARTY_NOTICES.md).
Google Chrome no se incluye en la ISO; los propietarios de una instalación
pueden elegir descargar otros navegadores o controladores desde sus proveedores.
