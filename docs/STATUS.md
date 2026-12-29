# Estado de validación · 28 de diciembre de 2026

- Revisiones fijadas en `flake.lock`, NixOS 26.11 y Home Manager 26.11.
- Pruebas del adaptador Calamares y preparación de destino: 5 correctas.
- Pruebas de fábrica: 6 correctas, con operaciones de disco simuladas.
- Integridad de los recursos y empaquetado: 13 parejas correctas, incluyendo
  comprobación de dimensiones 3840×2160 y geometría compartida de los SVG nuevos.
- Construidos con Nix: branding, tema Xfce, pruebas del instalador, extensión
  Calamares adaptada y herramientas de recuperación.
- `nix flake check` completado correctamente: recetas KDE/Xfce y comprobaciones.
- Evaluadas las recetas de instalación y de sistemas instalados. Las imágenes
  completas y el arranque en VM siguen pendientes.

El entorno de trabajo es Debian con Nix portable. Para las construcciones de
comprobación se desactivó el sandbox interno de Nix porque el contenedor rechaza
`setdomainname`. Esto no cambia las recetas ni desactiva el sandbox de la distro.

El cálculo de dependencias de la ISO Xfce requiere todavía unos **8,6 GiB sin
comprimir**, más espacio para construcción y la imagen. El entorno tiene un
sistema de archivos de 7,9 GB en total y alrededor de 3 GB libres. No cabe la
compilación completa. También hay un límite de 524288 inodos; se eliminó una
caché de Nixpkgs 25.11 que ya no se usa para poder continuar evaluando.

No se ha probado Calamares en una sesión gráfica real ni se ha formateado un
disco. No se debe quitar el bloqueo de restablecimiento de fábrica sin ejecutar
la matriz de pruebas documentada en una VM con discos desechables.
