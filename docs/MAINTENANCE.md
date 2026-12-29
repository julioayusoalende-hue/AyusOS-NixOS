# Actualizaciones, mantenimiento y copias

En el sistema instalado, Calamares activa `ayusos.maintenance.enable`.
La sesión live no ejecuta actualizaciones de sistema ni de Flatpak por temporizador.

- Cada día, con alimentación de red, se actualiza Nixpkgs 26.11 en un directorio
  temporal, se construye el sistema y se prepara la generación para el siguiente
  arranque. No se interrumpe la sesión ni se fuerza un reinicio.
- Si la construcción falla, se conserva el lock de la configuración instalada.
  La generación activa no se modifica. No hay todavía un canal de publicaciones
  AyusOS escalonadas ni un detector de fallo de arranque con rollback automático.
- La limpieza semanal conserva ocho generaciones y elimina cierres sin raíces.
  El punto de fábrica tiene una raíz propia y queda protegido. Se serializa
  la limpieza con las actualizaciones mediante un bloqueo.
- Btrfs ejecuta scrub mensual y Snapper crea instantáneas horarias con retención
  limitada. Son puntos locales de recuperación, no copias ante pérdida del disco.
- Flatpak y Flathub están configurados. Se actualizan diariamente las
  instalaciones de sistema y las de cada usuario; solo se eliminan runtimes sin
  uso. Una actualización fallida no ejecuta su posterior limpieza.

## Destino de backup pendiente

No se puede crear una copia externa sin un destino real y sus credenciales.
El módulo Restic está preparado, pero queda desactivado hasta configurarlos.
Contraseñas y credenciales se guardan en archivos privados fuera del almacén Nix.
Después de elegir un repositorio, configurar en `/etc/nixos/ayusos-profile.nix`:

```nix
ayusos.maintenance.backup.repository = "/mnt/copias/ayusos";
ayusos.maintenance.backup.passwordFile = "/var/lib/ayusos/secrets/restic-password";
```

La ruta de ejemplo debe ser un destino externo real montado de forma persistente,
no una carpeta de la raíz del sistema. Para un servicio remoto se usa su URI
Restic y un `environmentFile` privado cuando sea necesario.

Al activarse, Restic guarda diariamente `/home` y `/etc/nixos`, aplica retención
(7 diarias, 4 semanales, 6 mensuales) y verifica parte de los datos. No incluye
copias coherentes de bases de datos de servicios que se instalen después; esos
servicios requieren sus respectivos hooks. Tampoco hay todavía una prueba
periódica de restauración de documentos ni un asistente gráfico de alta del
repositorio. El producto no debe anunciar backups externos activos sin destino.
