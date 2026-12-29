set -euo pipefail
# Recovery uses small GTK dialogues and must remain visible even if graphics
# acceleration is unavailable or broken (e.g. software-only VirtIO).
# Scope the renderer to this assistant and honour an explicit override.
export GSK_RENDERER="${GSK_RENDERER:-cairo}"
if [ ! -f /etc/ayusos/live ]; then
  zenity --info --title="Restablecimiento de fábrica" --text="Para restablecer AyusOS, inicia el equipo desde el USB de instalación y abre Restablecimiento de fábrica. Así se restaura el sistema fuera de la sesión de trabajo."
  exit 0
fi
args=()
while read -r device filesystem; do
  [ "$filesystem" != btrfs ] || args+=("$device")
done < <(lsblk -prno NAME,FSTYPE)
if [ "${#args[@]}" = 0 ]; then
  zenity --error --text="No se encontró una partición Btrfs. Si está cifrada, desbloquéala con el gestor de particiones y déjala desmontada."
  exit 1
fi
device=$(zenity --list --title="Instalación que se restaurará" --column="Partición Btrfs" "${args[@]}" --width=600) || exit 0
mode=$(/run/wrappers/bin/pkexec /run/current-system/sw/bin/ayusos-factory-backend device-status --root "$device") || {
  zenity --error --text="No se pudo leer el punto de fábrica. Comprueba el registro y que la instalación esté desmontada."
  exit 1
}
operation="Reanudar el restablecimiento pendiente"
if [ "$mode" = new ]; then
  operation="Revisar el restablecimiento"
  mode=$(zenity --list --radiolist --title="Restablecimiento de fábrica" \
  --text="Elige qué conservar. Se restaurarán las cuentas y contraseñas originales de la instalación." \
  --column="" --column="Modo" --column="Acción" --hide-column=2 \
  TRUE keep-documents "Restaurar sistema conservando documentos, correo y preferencias personales" \
  FALSE erase-all "Borrar todos los documentos, aplicaciones y ajustes añadidos" --print-column=2 --width=760 --height=300) || exit 0
fi
case "$mode" in keep-documents|erase-all) ;; *) exit 1 ;; esac
if [ "$mode" = keep-documents ]; then
  retained="Se conserva todo el perfil personal: documentos, correo, preferencias y aplicaciones instaladas solo para el usuario."
else
  retained="Se elimina todo el contenido actual de las carpetas personales."
fi
zenity --question --title="$operation" --text="Instalación: $device

Se restauran el sistema, las aplicaciones, los ajustes y las cuentas y contraseñas iniciales.

$retained

Las cuentas añadidas después de instalar perderán el acceso. Si conservas los perfiles, sus archivos mantendrán el propietario numérico original. Un administrador deberá restablecer el acceso. No es un borrado seguro del disco y no elimina copias externas." --width=680 || exit 0
if [ ! -f /etc/ayusos/experimental-factory-reset ] && ! grep -qw ayusos.recovery=1 /proc/cmdline; then
  zenity --warning --text="Función experimental: inicia el USB con ayusos.recovery=1 para habilitarla. No se ha modificado el disco."
  exit 0
fi
confirmation=$(zenity --entry --title="Confirmación final" --text="El sistema y los datos indicados se sustituirán según la opción elegida. Escribe RESTABLECER para continuar.") || exit 0
[ "$confirmation" = RESTABLECER ] || exit 0
if /run/wrappers/bin/pkexec /run/current-system/sw/bin/ayusos-factory-backend device-restore --root "$device" --mode "$mode" --confirm "$confirmation"; then
  zenity --info --text="Restablecimiento completado. Reinicia y retira el USB."
else
  zenity --error --text="No se pudo completar el restablecimiento. Vuelve a seleccionar la misma partición para reanudar. Conserva el registro y las instantáneas."
fi
