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
arrancar el disco. Comprobar ambos escritorios, Chromium predeterminado,
aplicaciones, audio/vídeo, Bazaar y suspensión.
En ambas sesiones live y tras instalar, abrir Discos de GNOME y comprobar que
identifica el disco virtual sin modificar sus particiones.
En cada edición, arrancar primero sin red y comprobar que el escritorio carga.
Conectar la red, esperar el reintento de `ayusos-bazaar.service` y verificar
`flatpak info --system io.github.kolunmi.Bazaar`. Abrir Bazaar en español,
instalar y eliminar una aplicación de prueba. Desinstalar Bazaar, reiniciar
y confirmar que no reaparece. Comprobar que la sesión live no lo descarga.
Probar cifrado, actualización fallida, retorno a una generación anterior y los
dos modos de fábrica. No ejecutar pruebas destructivas en el disco del host.

La restauración de fábrica permanece bloqueada hasta completar la matriz de
[FACTORY-RESET.md](FACTORY-RESET.md).

## Comprobación de RC3 TESTING (pendiente de construcción)

La ejecución manual sin parámetros crea dos artefactos `ayusos-RC3-TESTING-{kde,xfce}`.
Para comprobarlos, ejecuta el workflow sobre el mismo commit con `build_run`
(ID de la compilación) y `approval_run` (ID de una ejecución con el artefacto
`approval-rc3`). La verificación usa la clave pública PEM de la variable
`AYUSOS_TESTING_PUBLIC_KEY`. No genera claves ni publica una versión.

El artefacto de aprobación debe contener `release.json`, su firma binaria
`release.sig` y los informes bajo `evidence/<sha256>`. El manifiesto firmado
incluye `channel` igual a `RC3-TESTING`, `approved` verdadero, `commit`,
`sequence` entero creciente, `previous` (revisión Nixpkgs de partida) y
`nixpkgs` (objeto `nodes.nixpkgs.locked` del lock probado). Cada entrada
de `images.kde` e `images.xfce` lleva `sha256` y `tests`. Cada prueba
debe indicar `pass` verdadero, el mismo `sha256` de la ISO y `evidence` con
el hash del informe. Véase el ejemplo sintético de `tests/test_update.py`.
La persona responsable de la firma debe revisar el contenido de los informes.
Las pruebas de RC1 o de imágenes pre-RC1 no acreditan una imagen nueva.
Además de las diez pruebas de RC1 por edición, se conservan las cuatro nuevas
pruebas para ambos escritorios: `chromium-theme`, `auto-update`,
`notification`, `external-backup`. KDE exige también `plasma-panel`,
`plasma-animations` y `dolphin-defaults`. RC3 exige además en ambas ediciones `printing`, `scanner`, `thunderbird-es`, `smb` y `flatpak-default-apps`, y en Xfce `xfce-panel`. El gate Flatpak comprueba la preinstalación real durante Calamares, primer arranque sin red, recuperación de descargas pendientes y respeto de las desinstalaciones voluntarias. Cada informe debe referirse al hash exacto de la imagen candidata. Véanse [la matriz RC2](RC2-DESKTOP.md) y [los cambios RC3](RC3-DEFAULT-APPS.md).

La entrega debe incluir también `issuedAt`, `expiresAt` y `managed` según
[el canal RC3 TESTING](MAINTENANCE.md). Junto a cada imagen se registra
`managed-packages.json`. Para una imagen conectada, provisiona el canal
antes de compilar y revisa que el commit de CI contenga esa configuración.
