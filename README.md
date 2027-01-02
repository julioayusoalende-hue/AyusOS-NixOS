# AyusOS · NixOS

<a href="https://sourceforge.net/projects/ayusos-linux/"><img align="right" width="125" src="https://b.sf-syn.com/badge_img/4175748/oss-users-love-us-white" alt="SourceForge · Users Love Us · AyusOS Linux"></a>

**AyusOS NixOS 1.0 estable**, basada en **NixOS 26.11**, con KDE Plasma y Xfce, instalador **Calamares**, generaciones declarativas y Btrfs con LUKS2 opcional.

**[Descarga oficial 1.0 STABLE en GitHub](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/tag/1.0-STABLE)** · [SHA-256 KDE](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/download/1.0-STABLE/AyusOS-NixOS-1.0-STABLE-kde.iso.sha256) · [SHA-256 Xfce](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/download/1.0-STABLE/AyusOS-NixOS-1.0-STABLE-xfce.iso.sha256). ISO completas verificadas en SourceForge: [KDE Plasma](https://downloads.sourceforge.net/project/ayusos-linux/nixos/1.0/AyusOS-NixOS-1.0-STABLE-kde.iso) · [SHA-256 KDE](https://downloads.sourceforge.net/project/ayusos-linux/nixos/1.0/AyusOS-NixOS-1.0-STABLE-kde.iso.sha256) · [Xfce](https://downloads.sourceforge.net/project/ayusos-linux/nixos/1.0/AyusOS-NixOS-1.0-STABLE-xfce.iso) · [SHA-256 Xfce](https://downloads.sourceforge.net/project/ayusos-linux/nixos/1.0/AyusOS-NixOS-1.0-STABLE-xfce.iso.sha256). [Verificación íntegra](https://github.com/julioayusoalende-hue/AyusOS-Linux/actions/runs/53269664080).

**Firma:** [MANIFEST.json](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/download/1.0-STABLE/MANIFEST.json), [firma original](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/download/1.0-STABLE/MANIFEST.json.sig) y [clave pública](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/download/1.0-STABLE/AyusOS-NixOS-PUBLIC-KEY.pem). SHA-256 de la clave PEM: `f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c`. Verifica con `openssl dgst -sha256 -verify AyusOS-NixOS-PUBLIC-KEY.pem -signature MANIFEST.json.sig MANIFEST.json` y comprueba la suma de tu ISO. La firma de descarga no autoriza por sí misma una actualización.

**Novedades:** configuración declarativa, canal propio estable con comprobación diaria persistente y notificaciones, actualizaciones firmadas con aceptación/cancelación y reinicio voluntario; impresión mediante IPP y descubrimiento de impresoras de red, cortafuegos conservado, HP Device Manager libre, SANE, Bazar y Flatpak. Las dos ISO exactas pasan la actualización gráfica y confirmación de arranque en VM. Los ensayos de motor, red y aplicaciones del código anterior no se atribuyen a las nuevas imágenes; consulta [QA-SUMMARY](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/download/1.0-STABLE/QA-SUMMARY.json).

Instalación UEFI, conexión a Internet y aprovisionamiento Flatpak durante la instalación. No se garantiza cada GPU/impresora/escáner físico y no se ha validado migración automática desde RC4. Prueba primero en una VM nueva. **Incidencia conocida:** HP Device Manager puede no descubrir automáticamente algunas HP que sí aparecen en las preferencias de impresoras. En una DeskJet 2720e real ha funcionado la búsqueda manual por IP; la corrección del descubrimiento automático está en pruebas. No desactives el cortafuegos. Consulta la [guía](https://github.com/julioayusoalende-hue/AyusOS-Linux/wiki/AyusOS-NixOS).

**Históricas**: [RC4 TESTING](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/tag/RC4-TESTING) · [RC3](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/tag/RC3-TESTING) · [RC2](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/tag/RC2-TESTING) · [RC1](https://github.com/julioayusoalende-hue/AyusOS-NixOS/releases/tag/RC1-TESTING).

[Web oficial](https://julioayusoalende-hue.github.io/AyusOS-Linux/) · [Wiki](https://github.com/julioayusoalende-hue/AyusOS-Linux/wiki) · [Comunidad oficial r/AyusOS](https://www.reddit.com/r/AyusOS/)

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
los usuarios. KDE y Xfce incorporan un acceso visible desde el primer inicio: explica el estado si Bazar todavía no está instalado. Hace falta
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
- KDE conserva el esquema AyusOSRolling y el tema global. La edición prepara el panel
  centrado, nuevos lanzadores, animaciones y preferencias de Dolphin; Chromium
  tiene el tema Aguamarina inicial, con apariencia del dispositivo. Véase
  [la matriz de pruebas de RC2](docs/RC2-DESKTOP.md).
- Xfce adapta Greybird-dark a los mismos colores e iconos AyusOS · Papirus Teal.
  En esta revisión, prepara un panel inferior único de 44 px, menú AyusOS,
  tareas mediante iconos y accesos equivalentes a KDE (Thunar y Terminal de Xfce),
  bandeja compacta, reloj y mostrar escritorio. El separador de equilibrio
  nativo centra el grupo inicial y es removible desde las preferencias del panel.
  Los perfiles existentes conservan sus ajustes.
  El panel nativo de Xfce no reproduce literalmente el efecto flotante de Plasma.
- SDDM y LightDM usan Quietud de Jade oscuro. La adaptación de Xfce cubre GTK 3;
  GTK 4/libadwaita y el acabado completo necesitan pruebas gráficas.

Los recursos de Rolling y su procedencia están en `assets/rolling/provenance.json`.
La nueva pareja tiene fuentes SVG y metadatos en `assets/quietud-de-jade`.
Para regenerarla: instalar `CairoSVG==2.9.1` y ejecutar
`python scripts/render_wallpapers.py`.

## Instalación y mantenimiento

Calamares permite seleccionar KDE o Xfce desde cualquiera de las dos imágenes.
Esta primera edición requiere **UEFI y Btrfs**. Crea subvolúmenes separados para
raíz, `/home`, `/nix`, registros, caché y el punto de fábrica. Ofrece LUKS2.
La instalación es en línea y requiere conexión a los cachés de Nix.

La versión 1.0 estable instala el canal STABLE activo, con índice firmado mediante la clave original. La comprobación diaria persistente detecta revisiones aprobadas y verificadas; el actualizador prepara el cambio únicamente tras la aceptación del usuario. El índice inicial está firmado, sin revisiones nuevas todavía. Las RC TESTING conservan su propio estado y no migran automáticamente.
No reinicia por sí sola. La generación nueva se usará
al reiniciar con consentimiento y las anteriores seguirán disponibles en GRUB.
Flatpak mantiene sus propios temporizadores. Incluye limpieza de generaciones,
scrub, instantáneas y soporte de backups cifrados con Restic. **Las copias
externas no están activas sin elegir un destino y credenciales reales.** La
actualización firmada solo distribuye revisiones Nixpkgs y un catálogo limitado,
no módulos ni servicios arbitrarios. Los saltos de rama mayor y las migraciones
entre candidatas requieren una validación independiente. La publicación desatendida con firma independiente y las migraciones mayores automáticas están pendientes de validación operativa. No hay rollback
por detección automática de un fallo de arranque.

[Detalles del mantenimiento y copias](docs/MAINTENANCE.md).

## Restablecimiento de fábrica

Calamares descarga las dos apps Flatpak seleccionadas desde Flathub durante la instalación en línea, antes de guardar el estado inicial. Si la descarga falla, el sistema arranca y reintenta automáticamente; no están incluidas en el USB Live. Calamares guarda el estado inicial tras configurar las cuentas y ese aprovisionamiento. El punto de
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
Hay pruebas unitarias de planificación, validación y conservación/borrado con
comandos de disco simulados; no sustituyen ensayos con Btrfs real ni cortes de luz.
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
