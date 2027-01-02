# Propuesta RC3: periféricos y aplicaciones de escritorio

**RC3 TESTING en preparación; no es una nueva ISO publicada ni una actualización del canal RC2.** El canal de actualizaciones se deja desactivado (`null`) en la candidata; no comparte la confianza ni la identidad de RC2. El workflow de esta rama solo prepara artefactos RC3 y no publica ni aprueba ninguna versión.

## Impresoras y escáneres

Las dos ediciones habilitan CUPS para imprimir en local y los controladores libres de HP (HPLIP, con HP Device Manager mediante la interfaz Qt5 oficial y sin plugin privativo). Las impresoras no se comparten por defecto; no se abren puertos ni se activa un servidor de impresión en red. En KDE se puede utilizar el gestor de impresoras integrado de Plasma; Xfce habilita la configuración gráfica de impresoras que ofrece su módulo upstream. Algunos modelos HP requieren software adicional del fabricante: no se incluye en la imagen por defecto.

SANE ofrece acceso a escáneres USB compatibles para el usuario con sesión local activa (`uaccess`). Se incorpora también sane-airscan como cliente para modelos compatibles eSCL/WSD, sin habilitar un servidor de escáner ni abrir el cortafuegos. **Skanlite** se incluye únicamente en KDE Plasma y **Escáner de documentos** (`simple-scan`) únicamente en Xfce. No se garantiza compatibilidad con todos los modelos físicos; las pruebas virtuales no sustituyen esa verificación.

## Thunderbird en español

El Thunderbird nativo de Nixpkgs permanece como único cliente preinstalado. Al compilar el pin actual (162.0), se incorpora el paquete oficial de idioma `es-ES` de Mozilla, verificado por SHA-256, como extensión de distribución. Las instalaciones con locale español tienen la preferencia inicial `es-ES`, modificable por el usuario; se conservan las preferencias del perfil. No se desactiva la verificación de firmas de extensiones. Si una futura revisión de Nixpkgs avanza Thunderbird y todavía no se ha validado su traducción, se mantiene el cliente actualizado en vez de bloquear una actualización ni reutilizar una traducción incompatible. Cualquier próxima ISO debe validar el paquete de idioma de su versión antes de publicarse.

## Aplicaciones Flatpak

**qBittorrent** (`org.qbittorrent.qBittorrent`) e **ISO Image Writer** (`org.kde.isoimagewriter`) se descargan para todo el equipo durante la instalación en línea, en una fase de Calamares posterior al sistema y las cuentas. Se usa el repositorio oficial Flathub con sus verificaciones activas, dentro del destino montado, sin ejecutar las aplicaciones instaladas. Su descarga y runtime no ocupan espacio en la ISO, no están disponibles en Live sin conexión y no se duplican como paquetes nativos. Si las dos descargas terminan, deben estar disponibles en el primer arranque incluso sin red.

La fase de descarga tiene un límite global de 20 minutos (más 15 segundos para terminar procesos). Si Flathub no está disponible, falla una descarga o se agota ese plazo, Calamares no invalida el sistema operativo: queda pendiente, se avisa al primer inicio de sesión y el servicio reintenta cada cinco minutos tras arrancar. Se recuerda por separado cada instalación confirmada; si el usuario desinstala una aplicación después, no se reinstala automáticamente. Los lanzadores oficiales aparecen cuando termine la descarga; no se crean accesos falsos mientras tanto.

El punto de fábrica se captura después del aprovisionamiento inicial: contiene las aplicaciones de fábrica que hayan terminado de instalarse y sus marcadores, nunca perfiles de uso posteriores. Btrfs comparte los bloques mediante copy-on-write; la instantánea retiene los bloques anteriores si los programas se actualizan o eliminan. Una restauración explícita de fábrica puede recuperar esas aplicaciones originales o reintentar las que quedaron pendientes. No equivale a reinstalarlas automáticamente durante el mantenimiento normal.

Consulta el estado con `journalctl -u ayusos-default-flatpaks.service`. Si tienes un Flathub personalizado, el servicio no lo sustituye ni desactiva sus comprobaciones, y rechaza el aprovisionamiento cuando no coincide con el origen oficial. Las aplicaciones se actualizan por el mantenimiento Flatpak existente, independientemente de las actualizaciones NixOS.

## Carpetas compartidas SMB

El pin actual incluye los clientes nativos: Dolphin utiliza KIO (`kio-extras`, enlazado a Samba, y `kio-fuse`); Thunar utiliza GVFS con su backend SMB. No hacen falta GCC ni activar un servidor Samba para abrir `smb://servidor/carpeta`. No se añade ni activa un servidor SMB al perfil de AyusOS. El diagnóstico de una incidencia de acceso debe distinguir autenticación, versión/protocolo de la unidad y resolución de nombres; se usará una carpeta autenticada desechable para probar ambas interfaces, sin credenciales ni NAS del usuario. Aún no se afirma corregida una incidencia de red real.

Antes de publicar una RC3 deben probarse los componentes del sistema y la instalación nativa de ambas imágenes exactas. No se modifica la rama, la etiqueta ni el canal RC2 durante esta preparación.

### Pruebas de integración antes de construir imágenes

`nix flake check` valida la configuración Live/instalada y los binarios reales de los backends y el paquete de idioma. Las pruebas nativas con dos VM privadas se ejecutan por separado con `nix build .#rc3-native-kde` y `nix build .#rc3-native-xfce` (no compilan una ISO). El servidor Samba autenticado solo existe en el laboratorio; se abre el gestor de archivos como usuario, se comprueba la copia del fichero sintético, el planificador CUPS local, SANE con un backend de pruebas, el lanzador de escáner y la interfaz española de Thunderbird. Estos son objetivos de pruebas, no resultados anticipados. El aprovisionamiento real desde Internet requiere además una instalación desechable conectada a Flathub; el laboratorio aislado no descarga aplicaciones al arrancar. El gate final exige que las apps estén instaladas antes de primer arranque, sean utilizables sin red, que la interrupción de Flathub no invalide el SO y que las instalaciones pendientes se recuperen tras reconexión respetando las eliminaciones voluntarias.
