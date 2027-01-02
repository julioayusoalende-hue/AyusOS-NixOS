"""Preinstall selected official Flatpaks into the freshly mounted NixOS target."""
import os
from pathlib import Path
import subprocess
import libcalamares


def pretty_name():
    return "Descargando las aplicaciones Flatpak predeterminadas"


def provision(root):
    # This job is called only after nixos-install and account creation, and
    # before the pristine factory snapshot. Never use the live root or an
    # already captured factory installation.
    root = Path(root).resolve(strict=True)
    if root == Path("/") or not os.path.ismount(root):
        raise ValueError("Se requiere el destino montado del instalador.")
    if not (root / "etc/NIXOS").is_file():
        raise ValueError("El destino no es una instalación NixOS.")
    state = root / "var/lib/ayusos"
    if state.resolve() != state or (state / "factory/manifest.json").exists():
        raise ValueError("Se rechazó un destino ya inicializado o no seguro.")
    state.mkdir(parents=True, mode=0o755, exist_ok=True)
    pending = state / "default-flatpaks-pending"
    fd = os.open(pending, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o644)
    os.close(fd)
    # nixos-enter uses the target system closure and a private mount
    # namespace, including its DNS bind mount. Only the trusted package
    # manager runs, not the downloaded applications. Do not inherit a live
    # D-Bus session, private environment or Flatpak installation override.
    prefix = "/nix/var/nix/profiles/system/sw/bin/"
    command = [
        "@AYUSOS_TIMEOUT@", "--kill-after=15s", "20m",
        "@AYUSOS_NIXOS_ENTER@", "--root", str(root), "--silent", "--",
        prefix + "env", "-i", "HOME=/root", "LANG=C.UTF-8",
        "PATH=" + prefix.rstrip("/"),
        "STATE_DIRECTORY=/var/lib/ayusos",
        "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt",
        prefix + "ayusos-install-default-flatpaks",
    ]
    completed = subprocess.run(command, check=False)
    return completed.returncode == 0 and (state / "default-flatpaks-installed").is_file()


def run():
    # A slow/unavailable external app server must not invalidate an otherwise
    # complete OS installation. The installed timer retries the same script,
    # and its per-app markers preserve intentional user removals.
    try:
        if provision(libcalamares.globalstorage.value("rootMountPoint")):
            return None
    except (OSError, TypeError, ValueError, subprocess.SubprocessError) as error:
        print("AyusOS: aprovisionamiento Flatpak aplazado:", str(error))
    print("AyusOS: aplicaciones Flatpak pendientes; se reintentará automáticamente cuando haya conexión.")
    return None
