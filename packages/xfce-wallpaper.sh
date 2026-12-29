# Called by Xfce autostart. Apply only to stock/empty wallpaper paths.
set -eu
state="${XDG_STATE_HOME:-$HOME/.local/state}/ayusos"
[ ! -e "$state/xfce-wallpaper-v1" ] || exit 0
for _ in $(seq 1 15); do
    properties=$(xfconf-query -c xfce4-desktop -l 2>/dev/null | grep '/last-image$' || true)
    # A fresh xfdesktop profile has no last-image properties yet.
    if [ -z "$properties" ]; then
        monitors=$(xrandr --query | awk '$2 == "connected" {print $1}' || true)
        for monitor in $monitors; do
            xfconf-query -c xfce4-desktop -p "/backdrop/screen0/monitor$monitor/workspace0/last-image" \
                -n -t string -s "$AYUSOS_WALLPAPER"
        done
    else
        failed=0
        while IFS= read -r property; do
            current=$(xfconf-query -c xfce4-desktop -p "$property")
            case "$current" in
                ""|*/backgrounds/xfce/*|*/backgrounds/xfce-backdrops/*)
                    xfconf-query -c xfce4-desktop -p "$property" -s "$AYUSOS_WALLPAPER" || failed=1 ;;
            esac
        done <<EOF
$properties
EOF
        [ "$failed" = 0 ] || exit 1
        mkdir -p "$state"
        touch "$state/xfce-wallpaper-v1"
        exit 0
    fi
    sleep 1
done
exit 1
