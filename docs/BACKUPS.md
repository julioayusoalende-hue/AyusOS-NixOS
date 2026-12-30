# Copias externas cifradas de AyusOS NixOS

Las instantáneas de Btrfs/Snapper y las generaciones de NixOS permiten volver
atrás en el mismo disco; **no** sustituyen a una copia independiente. AyusOS
incluye Restic para realizar copias cifradas de tus documentos y la configuración
de NixOS. No existe un destino predeterminado: mientras no lo autorices mediante
la configuración, no hay temporizador de copias ni envío de datos.

## Abrir el asistente de copias

En KDE o Xfce, busca «Copias de seguridad de AyusOS» en el menú de aplicaciones.
El asistente muestra si están activadas, el destino local, el último resultado y
la hora de la última copia y verificación correctas. También abre esta guía.
«Ver discos» muestra un inventario informativo con modelo, tamaño, UUID y montaje
de los volúmenes candidatos detectados, excluyendo los discos del sistema y los
UUID duplicados. No selecciona automáticamente un destino, ni monta o formatea.
El escritorio notifica el primer resultado correcto, un fallo y la recuperación
tras un fallo, sin repetir el aviso cada día mientras persista el mismo estado.
Es informativo: **no formatea ni monta discos, no cambia archivos de configuración,
no realiza escaladas gráficas y no guarda contraseñas**. En esta candidata el alta
del destino se confirma mediante los pasos de administración siguientes.

## 1. Seleccionar el disco externo

Usa un disco distinto del disco del sistema. Conecta un volumen ext4, Btrfs o XFS.
No se admite un destino FAT/exFAT/NTFS, un montaje de escritorio controlado por un
usuario, una carpeta de la raíz, ni un volumen de los mismos sistemas de archivos
que `/`, `/home` o `/etc/nixos`. Para no arriesgar datos, este procedimiento nunca
formatea el disco. Si contiene archivos previos, consérvalos; no uses su carpeta
como repositorio.

Comprueba el dispositivo, tamaño, sistema de archivos y UUID, por ejemplo con
Discos o el comando de consulta:

```sh
lsblk -o NAME,MODEL,SIZE,FSTYPE,UUID,MOUNTPOINTS
```

Anota el **UUID del sistema de archivos**, no el de la partición ni el de LUKS
si la unidad está cifrada. Si el dispositivo seleccionado es externo y el UUID
coincide con lo que esperabas, puedes configurar un montaje persistente en
`/etc/nixos/ayusos-profile.nix` (dentro de la expresión Nix):

```nix
fileSystems."/mnt/copias-ayusos" = {
  device = "/dev/disk/by-uuid/REEMPLAZAR-POR-UUID-REAL";
  fsType = "ext4"; # reemplaza por el tipo real (ext4, btrfs o xfs)
  options = [ "nofail" "x-systemd.device-timeout=10s" "nodev" "nosuid" "noexec" ];
};
```

El montaje debe exponerse desde la raíz de ese sistema de archivos, no desde un
bind mount ni una subcarpeta. Debe pertenecer a root y no permitir escritura al
grupo ni a otros usuarios. No cambies permisos de todo el disco de forma
recursiva. Si no está conectado al encender, vuelve a conectarlo y monta ese
volumen en la ruta confirmada. La copia fallará de forma segura si el montaje
no existe, el UUID no coincide, está en solo lectura o contiene enlaces,
permisos inseguros u otro montaje dentro del repositorio. No escribirá en la
carpeta del disco del sistema si la unidad se desmonta.

## 2. Crear la contraseña privada

Desde una terminal, como administrador:

```sh
sudo ayusos-backup password
```

Escribe una contraseña larga (al menos 12 caracteres) dos veces. No aparece
mientras escribes ni se pasa como argumento. Guárdala también en un lugar seguro,
separado del disco de copias. Si se pierde, los documentos cifrados no se pueden
recuperar. Puedes cancelar antes de confirmar la contraseña. Si el archivo ya
existe, el comando se niega a sustituirlo. Se guarda como
`/var/lib/ayusos/secrets/restic-password`, privado de root. No pongas la contraseña
ni las claves del proveedor dentro de archivos Nix; esos archivos y el almacén
pueden ser leídos o incluidos en copias.

## 3. Confirmar y activar la programación

Añade a tu perfil NixOS, usando **exactamente** el montaje y UUID verificados:

```nix
ayusos.maintenance.backup = {
  repository = "/mnt/copias-ayusos/ayusos-restic";
  mountPoint = "/mnt/copias-ayusos";
  filesystemUUID = "REEMPLAZAR-POR-UUID-REAL";
  initialize = true; # autoriza crear ese repositorio propio si no existe
  pruneManaged = false; # opt-in separado; véase Retención
};
```

Comprueba que el nombre de la carpeta es el elegido y que está vacía o es un
repositorio Restic existente que deseas usar con su contraseña correcta. No se
crea ningún repositorio en una carpeta con archivos ajenos, ni se borra su
contenido. `initialize = true` autoriza la creación del repositorio elegido; una
vez creado, puede volver a `false` para impedir recreaciones accidentales.

Activa la configuración declarativa de tu equipo (la instalada por AyusOS):

```sh
sudo nixos-rebuild switch --flake /etc/nixos#ayusos
findmnt --mountpoint /mnt/copias-ayusos -o TARGET,SOURCE,FSTYPE,UUID
sudo systemctl start ayusos-backup.service
```

Comprueba el resultado en el asistente, o con:

```sh
systemctl status ayusos-backup.service
journalctl -u ayusos-backup.service
systemctl list-timers ayusos-backup.timer
```

El temporizador consulta cada día (con dispersión de hasta una hora) y es
persistente: ejecuta una comprobación pendiente si el equipo estaba apagado. Si
faltaba el disco en el momento de la tarea, conecta y monta el destino y puedes
lanzar manualmente `sudo systemctl start ayusos-backup.service`; no se elige otro
disco por su cuenta. Si hay una actualización o mantenimiento en curso, la copia
espera hasta un minuto y, si el bloqueo sigue ocupado, queda aplazada para otra
ejecución. No lee la configuración de una transacción de actualización pendiente.
Mientras se realiza la copia, una actualización automática puede aplazarse para
evitar mezclar cambios de configuración. Una copia que no ha podido leer todos
los archivos o cuya verificación falla no se marca como correcta. No se eliminan bloqueos de Restic
automáticamente.

Se guardan `/home` y `/etc/nixos`, evitando las cachés y las papeleras personales
en sus ubicaciones habituales. No se recorren sistemas de archivos distintos
montados dentro de esos directorios; tampoco se incluyen bases de datos de
servicios con consistencia transaccional, discos adicionales o configuraciones
fuera de esas rutas. Los cambios manuales de archivos durante la copia no
constituyen una instantánea transaccional. Las copias verifican los índices y una muestra del 5 % de
los datos en cada ejecución, no todo el repositorio en cada ciclo.

### Retención opcional

Solo para un repositorio **dedicado** que tú administras, puedes elegir
`pruneManaged = true;`. Después de una copia y comprobación correctas, se
conservan 7 diarias, 4 semanales y 6 mensuales de las instantáneas creadas por
esta instalación. Restic filtra por una etiqueta aleatoria persistente propia
que guarda fuera de las rutas respaldadas; no selecciona instantáneas manuales
ni las de otras instalaciones. La fase `prune` elimina los objetos ya no
referenciados en ese repositorio. Deja `false` si el repositorio es compartido o
quieres conservar todo. No se conserva automáticamente una copia adicional en
otro dispositivo: mantén una estrategia de copias independiente.

## 4. Recuperar un documento sin sobrescribir los originales

No hay restauraciones automáticas. Conecta el disco correcto y verifica otra
vez su UUID mediante `findmnt` antes de abrir el repositorio; no continúes si no
coincide. Asegúrate de que no se está ejecutando la copia programada. Para elegir
una instantánea, en una terminal de administración (usa las rutas confirmadas):

```sh
sudo restic -r /mnt/copias-ayusos/ayusos-restic \
  --password-file /var/lib/ayusos/secrets/restic-password snapshots
```

Crea un destino de recuperación privado **nuevo y vacío**. Sustituye `ID` por la
instantánea elegida y el filtro por la ruta del documento que quieres recuperar:

```sh
sudo mkdir -m 0700 /var/tmp/ayusos-recuperacion-nueva &&
sudo restic -r /mnt/copias-ayusos/ayusos-restic \
  --password-file /var/lib/ayusos/secrets/restic-password \
  restore ID --include /home/USUARIO/Documentos/documento.pdf \
  --target /var/tmp/ayusos-recuperacion-nueva --verify
```

No uses `/` ni tu carpeta personal en `--target`: sobrescribiría archivos. Revisa
los documentos recuperados y copia únicamente lo que desees conservar a su
ubicación final, con los permisos correspondientes. No borres la copia original
hasta comprobar que la recuperación está bien.

## Destinos remotos (configuración avanzada)

Puedes especificar una URI Restic `sftp:`, `s3:`, `rest:`, `azure:`, `b2:`, `gs:`,
`swift:` o `rclone:` de un destino confiable, en vez de configurar `mountPoint` y
`filesystemUUID`. La activación autoriza transferir las rutas indicadas a ese
destino, cifradas por Restic. No hay proveedor configurado de antemano y no se
han validado servicios remotos reales en esta candidata. Elige un repositorio
privado, no incluyas contraseñas ni tokens en la URI. Se rechazan parámetros
de consulta, fragmentos y credenciales en la URI; solo se admite el usuario SSH
convencional `sftp:usuario@servidor:/ruta`. Usa un archivo privado para las
credenciales de acceso. Usa HTTPS o SSH; se rechaza HTTP sin cifrar y la URL
de autenticación Swift (`OS_AUTH_URL`) debe ser HTTPS. Los archivos auxiliares
no pueden especificar endpoints HTTP explícitos ni desactivar la comprobación
TLS. Los endpoints que el proveedor devuelve y la configuración avanzada del
backend requieren validación propia. Deja `initialize` y
`pruneManaged` desactivados salvo que autorices expresamente un repositorio propio.

Para un proveedor que necesite variables de acceso, selecciona un archivo privado
con `environmentFile` (root 0600/0400, fuera de las rutas respaldadas y del almacén
Nix). Usa una entrada `VARIABLE=valor` por línea (comillas si hay espacios), sin
instrucciones de shell, sustituciones, comandos ni parámetros de Restic. Se
admiten las variables habituales de acceso AWS (ACCESS_KEY_ID, SECRET_ACCESS_KEY,
SESSION_TOKEN, DEFAULT_REGION, REGION), B2 (ACCOUNT_ID, ACCOUNT_KEY), Azure
(ACCOUNT_NAME, ACCOUNT_KEY, ACCOUNT_SAS), Google (PROJECT_ID,
APPLICATION_CREDENTIALS), Swift/OpenStack (OS_USERNAME, OS_PASSWORD, OS_AUTH_URL,
OS_PROJECT_NAME, OS_USER_DOMAIN_NAME, OS_PROJECT_DOMAIN_NAME, OS_REGION_NAME,
OS_APPLICATION_CREDENTIAL_ID, OS_APPLICATION_CREDENTIAL_SECRET, OS_AUTH_TOKEN),
RESTIC_REST_USERNAME, RESTIC_REST_PASSWORD y RCLONE_CONFIG. Los archivos auxiliares
Google/Rclone deben cumplir también las reglas de privacidad. Configura SSH de
forma segura por separado si usas SFTP. No se aceptan comandos arbitrarios desde
archivos de credenciales.

Para desactivar las copias externas, vuelve a `repository = null;` y aplica la
configuración. Esto no borra el repositorio ni sus documentos.
