# Primera estable propuesta: 1.0-STABLE (candidata privada)

No es una publicación ni una promesa de estabilidad. Base exacta RC4
53ce7e0708052729b4689f26026750c5a652d9e9; candidato de transacción
d18422e95cee51cef00b6e1bff3e8f5272acf2a3; módulo periféricos c6d8bb7032ac46c48180971c85aa25b8de5eee91,
SHA256 f7d88151686dfaa78543a56fdf275d906746f7d4a4d70600fed124447059f433.
Nixpkgs sin cambio c0e0185d28c3e3e945c9a937dc59cc1f7ea5c684; Home Manager sin cambio.
No nuevas claves ni canal remoto, no migración RC4 ni cambios del sistema real.

## Contrato de revisión estable
Instalación nueva: identidad 1.0-STABLE / NixOS 26.11 / STABLE, canal separado
en https://raw.githubusercontent.com/julioayusoalende-hue/AyusOS-NixOS/stable-channel,
clave pública original SHA256 f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c.
No configurar canal en Live, no coexistir con TESTING. El servidor requiere
feed atómico index.json+index.sig auténtico antes de publicar ISO.
El esquema 4 es el único aceptado por la ruta estable real; aristas
inmutables aprobadas esquema 3. Los modos directos 2/3 permanecen sólo
para reejecutar pruebas históricas de laboratorio; la entrada real rechaza
cualquier configuración distinta del esquema 4 y clave/URL fijadas.

Revisiones rutinarias aprobadas llevan previous/nixpkgs (pin NAR y versión
NixOS real), managed (paquetes curados y hash de catálogo anterior/nuevo),
source (catálogo declarativo anterior/nuevo y lista ordenada de ficheros
permitidos; cada entrada path/beforeSha256/afterSha256/data base64 exacta),
validation.kde/xfce (candidateSha256 y todas las pruebas con digest de
evidencia y pass=true). El candidateSha256 es el SHA256 de JSON canónico
ASCII ordenado sin espacios, de productRelease, commit, previous, nixpkgs,
managed, source. No exige ISO por cada revisión. Exige evidencia de
construcción/cierre, sesión, branding, impresión, lanzadores, actualización
firmada, replay, rollback, interrupciones, guardas de mantenimiento y
preservación usuario. El publicador genera pruebas reales y las vincula;
no se admiten PASS inventados.

Inventario de origen derivado de los bytes de assets/config/modules/packages/scripts
en el cierre NixOS. La revisión propia puede cambiar configuraciones
declarativas KWin y Dolphin de sistema, con esquema de secciones/claves/valores
cerrado, no preferencias de usuario, comandos, módulos Nix arbitrarios,
rutas externas, ejecutables, trust/actualizador o hardware. Catálogo de
ficheros extensible por revisión del actualizador (no una autorización a
instalar código arbitrario). Las mejoras de código/activos de otro tipo
requieren ampliar el catálogo y su validador/rollback, no prometer que
cualquier modificación ya es actualizable. Las revisiones rutinarias de
pin/paquetes y valores declarativos permitidos no precisan generar ISO.
Saltos mayores quedan en aviso firmado y revisión; no se aplican
automáticamente. CI de nueva ISO tras mayor separado.

## Historial para equipos apagados durante varias revisiones

Índice fresco firmado schemaVersion=4 con product,productRelease,channel,
sequence,issuedAt,expiresAt,base,head,baseSequence,headSequence,edges,major.
Base y head son triple de SHA256 nixpkgsSha256 (JSON canónico del pin),
managedSha256 (bytes catálogo paquetes), sourceSha256 (JSON canónico del
mapa gestionado). Hasta 64 aristas, 4MiB índice, orden estrictamente creciente,
sin bucles y cadena exacta de base/destino. Cada arista aprobada de
mantenimiento schema3 se conserva inmutable: base64 canónica del
manifest, signature y approvedAt histórico dentro de su vigencia
original. Índice nuevo y vigente autentica expresamente esa arista histórica;
no se acepta un manifiesto caducado directo ni se altera su secuencia/bytes.
Dos watermarks independientes para índice y arista seleccionada. El watermark
de índice conserva vínculos de estado y hash de cada arista; una edición
posterior no puede reescribir ni retroceder su historia. Puede anexar o retirar
un prefijo probado y restaurar un prefijo anterior sólo si ancla exactamente
la base observada y conserva todo el sufijo, sin cambiar aristas conocidas.
Se retiene memoria de hasta 128 estados; truncar el conocimiento local sólo
cuando la secuencia aplicada demuestra que el prefijo ya está superado.
Las firmas RSA tienen tamaño exacto de módulo (384 bytes clave original). El cliente
elige sólo desde su triple exacto y no retrocede a una secuencia aplicada.
Una sola revisión por arranque confirmado; tras confirmar se comprueba la
siguiente. Si se cortó la cadena, no coincide la base, expiró el índice o
se violó replay, no se actúa. Sin salto arbitrario. El publicador debe
mantener historial firmado vigente (heartbeat), preparar puentes acumulativos
auditados antes de agotar retención, y nunca eliminar silenciosamente una base
soportada. Major:null o aviso firmado pendiente independiente; nunca
consume la secuencia de una arista rutinaria. Índice vacío base=head y
baseSequence=headSequence es estado inicial o actual.

Protección de transacción retiene índice exacto, firma, watermark y tiempo de
aceptación, además del manifiesto de arista. La frescura del índice se
revalida durante preparación/activación; tras el arranque, la confirmación
histórica autentica la prueba previamente aceptada sin reinterpretarla como
una nueva autorización. No modificar la fuente de confianza ni exportar
secretos. No producción todavía.

## Capacidad y futuras versiones del actualizador (pendiente de laboratorio)

La capacidad de 64 aristas / 4MiB es un límite duro y el cliente conserva
hasta 128 estados conocidos. Las pruebas verifican rechazo sin modificación
al exceder el límite y que una poda local sólo alcanza el prefijo aplicado.
No se debe esperar a llenar el historial: el publicador vigilará la capacidad
y deberá ofrecer migración de protocolo compatible antes del límite.
No hay un salto automático a una base no probada ni una caducidad ignorada.

Propuesta de evolución: migración de actualización a protocolo versionado
(páginas autenticadas referenciadas por índice fresco, o aristas acumulativas
validadas desde bases explícitas). Hasta que ese protocolo pase sus pruebas
de replay/corte/rollback, un cliente con base fuera de la cadena permanece
seguro y requiere reconciliación guiada; jamás se autoriza sobreescritura.
Para actualizar código del propio gestor o módulos no admitidos por el
catálogo declarativo actual se prevé un paquete de migración de fuente
gestionada independiente, firmado con la clave original, con identidad y
versión exactas, catálogo de paths y hashes base/destino explícito,
verificación externa antes de ejecutar, staging/cierre y pruebas KDE/Xfce,
protección del gestor/generación antiguos, recuperación del diario y
consentimiento separado. La técnica de activación firmada RC4 V4 ya
demostró el patrón básico de instalación/rollback con clave sintética,
pero NO demuestra que esta migración futura del gestor esté implementada.
Un paquete de migración probado entregaría esa mejora sin reinstalar ISO;
no se publicará ni automatizará hasta disponer de protocolo y pruebas
nativas exactas. No se amplía aquí la lista a archivos arbitrarios ni shell.

## Transacción y mantenimiento
Calamares materializa sólo el nuevo payload gestionado en modos 0755 (directorios),
0644/0755 (ficheros), verifica bytes y propiedad, y materializa alias internos
relativos de arte como ficheros regulares exactos. Reintento sólo si contenido
preexistente idéntico; no reescribir hardware ni configuración personalizada.
Raíz fija /etc/nixos con propiedad root y instantánea completa, incluidas
configuración hardware y personalizada. Copia temporal, cambios exactos,
verificación de árbol y catálogo efectivo del cierre antes de seleccionar.
Diario/raíz GC anterior y nueva autenticados, bloqueo compartido no
bloqueante, anti-replay duradero, protección ante cortes; no reinicio.
La actualización rutinaria se prepara desatendida sólo si la política
valida firma, versión, evidencia, catálogo, compatibilidad, alimentación,
perfil arrancado y recuperación. Check-only explícito no ejecuta builds ni
reconcilia diarios; apply manual exige digest exacto revalidado.
Una sola generación preparada; no apilar. Tras arranque voluntario
confirmación explícita de funcionamiento libera raíces, mantiene ocho
generaciones por política. Si el usuario elige anterior, se mantiene
bloqueo de replay. Recuperación administrativa explícita
--restore-rollback restaura bytes originales exactos, conserva raíces y
watermark; no limpia registros a mano.

Unidades / temporizadores: ayusos-stable-update diario, Persistent=true,
RandomizedDelaySec=2h; ayusos-stable-check check-only, recuperación inicial
ayusos-stable-update-recover. Limpieza semanal persistente, compite bajo
flock y queda bloqueada si diario/raíz protegida existe. Flatpak system
diario persistente en mismo lock, user scope separado. Provisión y Bazar
concurrencia controlada, no ejecutar en Live. GUI «AyusOS · Actualizaciones»
status/watch y PolKit únicamente check-only local+active; apply y confirm
requieren pkexec/consentimiento, reboot voluntario con guardas de sesión.

## Pruebas necesarias antes de publicar
Además de sintéticas e identidad Nix, comprobar en VM KDE y Xfce las imágenes
exactas, instalación y recuperación, no feed Live, notificación/consentimiento
real, revisión sólo fichero, sólo pin/catálogo, ambas, cambio externo,
power-cut, rollback/source exacto, protección GC, replay/mayor, Flatpak,
impresión IPv4/v6, usuario y branding. No se declaran cubiertas por el
candidato de actualización de RC4. No firmar ni publicar antes de auditoría.
