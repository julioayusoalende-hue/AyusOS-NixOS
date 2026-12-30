# Propuesta RC3: periféricos y aplicaciones de escritorio

**En desarrollo; no es una nueva ISO publicada ni una actualización del canal RC2.** El canal de actualizaciones se deja desactivado (`null`) en la candidata; no comparte la confianza ni la identidad de RC2. No se debe ejecutar el workflow de compilación/publicación RC2 sobre esta rama.

## Impresoras y escáneres

Las dos ediciones habilitan CUPS para imprimir en local y los controladores libres de HP (HPLIP, sin plugin privativo ni la interfaz antigua Qt5). Las impresoras no se comparten por defecto; no se abren puertos ni se activa un servidor de impresión en red. En KDE se puede utilizar el gestor de impresoras integrado de Plasma; Xfce habilita la configuración gráfica de impresoras que ofrece su módulo upstream. Algunos modelos HP requieren software adicional del fabricante: no se incluye en la imagen por defecto.

SANE ofrece acceso a escáneres USB compatibles para el usuario con sesión local activa (`uaccess`). Se incorpora también sane-airscan como cliente para modelos compatibles eSCL/WSD, sin habilitar un servidor de escáner ni abrir el cortafuegos. **Skanlite** se incluye únicamente en KDE Plasma y **Escáner de documentos** (`simple-scan`) únicamente en Xfce. No se garantiza compatibilidad con todos los modelos físicos; las pruebas virtuales no sustituyen esa verificación.

## Thunderbird en español

El Thunderbird nativo de Nixpkgs permanece como único cliente preinstalado. Al compilar el pin actual (162.0), se incorpora el paquete oficial de idioma `es-ES` de Mozilla, verificado por SHA-256, como extensión de distribución. Las instalaciones con locale español tienen la preferencia inicial `es-ES`, modificable por el usuario; se conservan las preferencias del perfil. No se desactiva la verificación de firmas de extensiones. Si una futura revisión de Nixpkgs avanza Thunderbird y todavía no se ha validado su traducción, se mantiene el cliente actualizado en vez de bloquear una actualización ni reutilizar una traducción incompatible. Cualquier próxima ISO debe validar el paquete de idioma de su versión antes de publicarse.

## Aplicaciones Flatpak

Por el mismo mecanismo que Bazar, **qBittorrent** (`org.qbittorrent.qBittorrent`) e **ISO Image Writer** (`org.kde.isoimagewriter`) se descargan automáticamente para todo el equipo tras instalar el sistema, desde el repositorio oficial Flathub con sus verificaciones activas. No son binarios incorporados a la ISO: necesitan Internet y espacio en disco tras la instalación. No se duplican como paquetes nativos. Los lanzadores oficiales aparecen cuando termine la descarga; no se crean accesos falsos mientras tanto. No se descargan en Live ni bloquean el inicio de sesión. Ante una interrupción se reintenta cada cinco minutos y se recuerda por separado cada instalación confirmada; si el usuario desinstala una aplicación después, no se reinstala automáticamente.

Consulta el estado con `journalctl -u ayusos-default-flatpaks.service`. Si tienes un Flathub personalizado, el servicio no lo sustituye ni desactiva sus comprobaciones, y rechaza el aprovisionamiento cuando no coincide con el origen oficial. Las aplicaciones se actualizan por el mantenimiento Flatpak existente, independientemente de las actualizaciones NixOS.

## Carpetas compartidas SMB

El pin actual incluye los clientes nativos: Dolphin utiliza KIO (`kio-extras`, enlazado a Samba, y `kio-fuse`); Thunar utiliza GVFS con su backend SMB. No hacen falta GCC ni activar un servidor Samba para abrir `smb://servidor/carpeta`. No se añade ni activa un servidor SMB al perfil de AyusOS. El diagnóstico de una incidencia de acceso debe distinguir autenticación, versión/protocolo de la unidad y resolución de nombres; se usará una carpeta autenticada desechable para probar ambas interfaces, sin credenciales ni NAS del usuario. Aún no se afirma corregida una incidencia de red real.

Antes de publicar una RC3 deben probarse los componentes del sistema y la instalación nativa de ambas imágenes exactas. No se modifica la rama, la etiqueta ni el canal RC2 durante esta preparación.

### Pruebas de integración antes de construir imágenes

`nix flake check` valida la configuración Live/instalada y los binarios reales de los backends y el paquete de idioma. Las pruebas nativas con dos VM privadas se ejecutan por separado con `nix build .#rc3-native-kde` y `nix build .#rc3-native-xfce` (no compilan una ISO). El servidor Samba autenticado solo existe en el laboratorio; se abre el gestor de archivos como usuario, se comprueba la copia del fichero sintético, el planificador CUPS local, SANE con un backend de pruebas, el lanzador de escáner y la interfaz española de Thunderbird. Estos son objetivos de pruebas, no resultados anticipados. El aprovisionamiento real desde Internet requiere además una instalación desechable conectada a Flathub; el laboratorio aislado no descarga aplicaciones al arrancar.
