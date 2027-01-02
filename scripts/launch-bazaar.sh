# The panel must resolve the same desktop ID while Bazaar installs asynchronously.
# Never reinstall or elevate here, including when a user explicitly removed it.
app=io.github.kolunmi.Bazaar
scope=
if flatpak info --user "$app" >/dev/null 2>&1; then
  scope=--user
elif flatpak info --system "$app" >/dev/null 2>&1; then
  scope=--system
fi
if [[ -n "$scope" ]]; then
  # Match Flatpak's exported desktop entry: grant URL/file arguments through
  # the document portal, without broadening the application's sandbox.
  if (( $# )); then
    exec flatpak run "$scope" --file-forwarding "$app" @@u "$@" @@
  fi
  exec flatpak run "$scope" "$app"
fi
if [[ -e "${AYUSOS_BAZAAR_LIVE_MARKER:-/etc/ayusos/live}" ]]; then
  message='Bazar estará disponible después de instalar AyusOS y conectarte a Internet. No se instala automáticamente en la sesión Live.'
elif [[ -e "${AYUSOS_BAZAAR_INSTALLED_MARKER:-/var/lib/ayusos/bazaar-installed}" ]]; then
  message='Bazar no está instalado. Si lo has desinstalado, se respetará tu decisión. Puedes volver a instalarlo desde Flathub cuando quieras.'
else
  message='Bazar aún no está instalado. Comprueba tu conexión a Internet: AyusOS lo instalará en segundo plano y reintentará si falla la descarga.'
fi
if [[ ${AYUSOS_BAZAAR_DIALOG:-kdialog} == zenity ]]; then
  exec zenity --info --title=Bazar --no-markup --width=460 --text="$message"
fi
exec kdialog --title Bazar --msgbox "$message"
