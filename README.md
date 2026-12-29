# AyusOS · NixOS

Distribución en desarrollo basada en **NixOS 26.11**, con KDE Plasma y Xfce,
instalador **Calamares**, Btrfs y configuración declarativa. Niri queda aparcado.

**Estado de desarrollo.** Se ha probado la instalación de ambas ediciones en
máquinas virtuales UEFI. Quedan pendientes las pruebas de hardware real,
especialmente de gráficos NVIDIA y Bluetooth.

| KDE Plasma | Xfce |
| --- | --- |
| ![Dolphin en Plasma](installer/branding/ayusos/kde.png) | ![Thunar en Xfce](installer/branding/ayusos/xfce.png) |

El proyecto incluye recetas para construir ambas imágenes, módulos de sistema,
adaptación de Calamares, pruebas y un workflow de compilación.

## Escritorio y aplicaciones

Ambos perfiles incluyen LibreOffice, GIMP, Okular, Haruna, Thunderbird y
**Google Chrome como navegador predeterminado**. FFmpeg y los plugins de
GStreamer amplían el soporte multimedia. No se garantiza cualquier archivo,
servicio con DRM o dispositivo sin probarlo.

Flatpak y Flathub están configurados, con Discover en KDE y GNOME Software en
Xfce. Se actualizan las instalaciones del sistema y del usuario, y se limpian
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
- KDE conserva el esquema AyusOSRolling, tema global y panel, con rutas y
  lanzadores adaptados a NixOS y a las aplicaciones presentes.
- Xfce adapta Greybird-dark a los mismos colores e iconos AyusOS · Papirus Teal.
- SDDM utiliza Quietud de Jade oscuro. La adaptación de Xfce cubre GTK 3;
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

El sistema instalado prepara actualizaciones para el siguiente arranque sin
interrumpir la sesión. Incluye limpieza de generaciones, scrub, instantáneas y
soporte de backups cifrados con Restic. **Los backups externos necesitan un
destino y credenciales reales; no están activos sin configurarlos.** No hay aún
un canal propio de actualizaciones escalonadas ni rollback automático por fallo
de arranque.

[Detalles del mantenimiento y copias](docs/MAINTENANCE.md).

## Restablecimiento de fábrica

Calamares guarda el estado inicial tras configurar las cuentas. El punto de
fábrica es independiente de las instantáneas de mantenimiento y tiene un GC root
que protege la generación original.

La interfaz ofrece:

1. Restaurar el sistema conservando **todo el perfil personal**, incluidos
   documentos, correo, preferencias y aplicaciones instaladas solo para el usuario.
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
Los módulos activan SDDM; resolver cualquier gestor de acceso anterior antes
de construir una configuración existente.

`homeManagerModules.niri` es un borrador independiente: no importarlo en KDE o
Xfce. Las nuevas ISO son x86_64; no hay soporte ARM validado.
