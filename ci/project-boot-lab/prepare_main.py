"""Entrypoint placed inside a separately signed immutable bootstrap.

Caller must first authenticate the complete launcher with the original
installed PEM, from a root-owned not-user-writable copy. This entrypoint
reauthenticates signed migration artifacts and actual installed state.
"""
import os
import sys
from pathlib import Path
import project_migration as PM
import stable_policy as P
import project_legacy_update as L
import project_operator as O
import project_operator_cli as CLI

def main(artifacts):
    if os.geteuid()!=0 or Path("/etc/ayusos/live").exists():
        raise SystemExit("Sólo sistema estable instalado y permisos de administración.")
    if sys.argv[1:] not in (["--prepare"],["--resume"],["--rollback"]):
        raise SystemExit("Uso: --prepare | --resume | --rollback")
    etc=Path("/etc/ayusos")
    if (etc/"testing-channel.json").exists() or not (etc/"stable-channel.json").is_file():
        raise SystemExit("Canal estable inactivo o testing presente.")
    key=etc/"stable-update-public.pem"
    cfg=(etc/"stable-channel.json").read_bytes()
    identity=P.identity((etc/"release-identity.json").read_bytes())
    tx=L.StableTransaction(Path("/etc/nixos"),Path("/var/lib/ayusos"),Path("/nix/var/nix/profiles/system"),
                 Path("/run/booted-system"),Path("/proc/sys/kernel/random/boot_id"),identity)
    tx.set_trust(key,cfg)
    common=dict(machine_hash=CLI.machine())
    if sys.argv[1:] == ["--resume"]:
        result=O.resume_prepare(tx,key,cfg,**common)
    else:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise SystemExit("Se requiere una confirmación interactiva.")
        prompt=("¿Preparar la actualización de AyusOS? Conserva tus datos y no reinicia."
                if sys.argv[1:] == ["--prepare"] else "¿Restaurar la generación anterior para el próximo arranque?")
        if input(prompt+" Escribe SI para continuar: ")!="SI":
            raise SystemExit("Cancelado; no se modificó el sistema.")
        if sys.argv[1:] == ["--prepare"]:
            result=O.prepare(tx,key,cfg,artifacts,consent=True,**common)
        else:
            result=O.rollback(tx,key,cfg,consent=True,**common)
    print(result)
