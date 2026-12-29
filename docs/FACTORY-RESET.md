# Restablecimiento de fábrica

**Función experimental para discos de prueba.** Para iniciar una operación
desde el USB, edita la entrada de GRUB con E, añade `ayusos.recovery=1` al final
de la línea que empieza por `linux` y arranca con Ctrl+X. También se puede
habilitar en una imagen de pruebas con
`ayusos.factoryReset.enableExperimentalRecovery = true`.

## Comportamiento

- **Conservar perfil personal:** restaura sistema, paquetes globales, configuración
  global y cuentas/contraseñas iniciales. Conserva íntegramente `/home`, incluidos
  documentos, correo, preferencias y Flatpaks instalados solo para el usuario.
- **Borrar datos personales:** además restaura el `/home` inicial. Elimina las
  aplicaciones y datos añadidos desde la instalación, incluidos Flatpaks.
- Las cuentas añadidas después de instalar desaparecen en ambos modos. En el
  modo de conservación, los archivos mantienen sus UID y GID numéricos.
  Un administrador debe revisar la propiedad antes de asignar de nuevo esos
  identificadores y restablecer el acceso de las cuentas correspondientes.
- Se conservan el cifrado del disco y la contraseña de desbloqueo LUKS.
- No es un borrado seguro del soporte ni afecta a copias externas.

El punto de fábrica se crea tras el módulo `users` de Calamares y antes de
`umount`. Son instantáneas Btrfs de solo lectura de raíz y `/home`, almacenadas
fuera de ambos en `@factory`, con permisos 0700. Un GC root conserva el cierre
Nix de la instalación original. La limpieza normal no lo elimina.

## Ejecución fuera de línea

La recuperación se realiza desde el USB de AyusOS, con la instalación desmontada.
El menú ofrece ambos modos, revisión y confirmación textual `RESTABLECER`, además
de elevación a administrador. Si hay LUKS, debe desbloquearse primero el
volumen sin dejar el sistema de archivos montado.

El backend valida el UUID y rechaza volúmenes montados. Prepara nuevos
subvolúmenes desde el punto de fábrica y conserva los anteriores hasta instalar
la generación original y el cargador. Después elimina el estado sustituido.
## Reanudación

El proceso se ejecuta en `ayusos-restore.service`, con un espacio de montajes
privado. Si muere por una señal anormal, systemd lo vuelve a iniciar a los dos
segundos. Hay un máximo de tres arranques en diez minutos. Los errores de
validación detienen la operación.

Después de un apagado, vuelve a arrancar el USB antes de usar la instalación.
Hay dos maneras de continuar.

- Con el asistente, inicia el entorno de recuperación como se indica arriba.
  Selecciona la misma partición y confirma la operación pendiente. El registro
  determina el modo y los pasos que faltan.
- Para reanudar durante el arranque, añade `ayusos.resume=UUID` en la línea
  del kernel de la ISO. Sustituye UUID por el UUID Btrfs obtenido con
  `lsblk -f` en el equipo de prueba. Usa el UUID del sistema de archivos,
  no el PARTUUID ni el de la partición EFI. Este arranque solo continúa una
  operación ya iniciada. No inicia otra si no encuentra registro.
  En volúmenes cifrados que requieren desbloqueo manual, usa el asistente.

Consulta `journalctl -b -u ayusos-resume -u ayusos-restore` en la sesión live.
El registro `@factory/transaction.json` v2 contiene el modo, la generación,
los UUID, la fase y los identificadores Btrfs antes y después del intercambio.
Cada intercambio es atómico. La operación completa puede quedar en un estado
mixto hasta que finalice. Evita usar el sistema a medio restaurar o crear datos
en él. El modo de borrado seguirá eliminando el perfil anterior al reanudar.
Los registros antiguos o incompatibles requieren revisión manual. Conserva el
registro y los subvolúmenes en ese caso.

## Pruebas que bloquean la publicación

1. Instalación limpia UEFI+Btrfs, con y sin LUKS2, KDE y Xfce.
2. Crear documentos, correo, configuración y aplicaciones globales/de usuario.
3. Actualizar varias generaciones y ejecutar GC; comprobar que el punto original
   y su cierre siguen disponibles.
4. Restablecer conservando perfil; arrancar y comparar datos/permisos.
5. Repetir con borrado personal; comprobar estado inicial y Flatpak.
6. Verificar rechazo del sistema en uso, UUID incorrecto y medio incompleto.
7. Interrumpir cada fase de la operación en un disco virtual desechable y
   documentar/reparar su recuperación antes de quitar el bloqueo experimental.

Las pruebas unitarias actuales cubren planes, validaciones y confirmación. No
sustituyen este ensayo sobre un sistema de archivos real.
