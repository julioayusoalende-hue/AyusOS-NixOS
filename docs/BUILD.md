# Compilar y probar AyusOS

Requiere Linux x86_64 con Nix, flakes activados, al menos 8 GB RAM y unos
40–60 GB libres para el almacén, dependencias, temporales e imágenes. La ISO
es de instalación **en línea**: descarga el cierre elegido desde los cachés de Nix.

```sh
nix flake check --print-build-logs
nix build .#iso-kde --print-build-logs
# o
nix build .#iso-xfce --print-build-logs
sha256sum result/iso/*.iso
```

Ambas sesiones live permiten elegir KDE o Xfce como destino. La primera edición
requiere UEFI y Btrfs, con `/home` y `/nix` en subvolúmenes del mismo volumen.
Calamares ofrece LUKS2; no se formatea nada sin el resumen y confirmación del
instalador. No hay soporte BIOS validado ni instalación sin conexión completa.

El workflow `Validate and build AyusOS` comprueba cada push/PR. Su ejecución
manual construye las dos ISO y adjunta imágenes y sumas como artefactos durante
14 días. No publica versiones ni hace despliegues.

## Validación de una imagen

Arrancar desde la ISO en una VM UEFI con disco desechable (40 GB mínimo,
64 GB recomendados) y al menos 4 GB RAM. Completar Calamares, quitar el medio y
arrancar el disco. Comprobar ambos escritorios, Chrome predeterminado,
aplicaciones, audio/vídeo, Flathub/Discover o Software y suspensión.
Probar cifrado, actualización fallida, retorno a una generación anterior y los
dos modos de fábrica. No ejecutar pruebas destructivas en el disco del host.

La restauración de fábrica permanece bloqueada hasta completar la matriz de
[FACTORY-RESET.md](FACTORY-RESET.md).
