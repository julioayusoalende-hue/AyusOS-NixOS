"""One-time project transition operator. Fixed production paths.

Preparation is supplied by a separately authenticated installer. This
immutable installed operator can resume, confirm or deliberately roll back
only an already armed, signed project transaction. No arbitrary commands,
no automatic restart, no root action on untrusted input.
"""
import os
from pathlib import Path
import re
import sys
import time
import stable_policy as P
import project_migration as PM
import project_legacy_update as L
import project_operator as O

def machine():
    data=Path("/etc/machine-id").read_bytes()
    PM.check(re.fullmatch(rb"[0-9a-f]{32}\n?",data) and data.strip()!=b"0"*32,"machine identity")
    return PM.sha(data.strip())

def main():
    if os.geteuid()!=0 or Path("/etc/ayusos/live").exists():
        raise SystemExit("Sólo sistema estable instalado y permisos de administración.")
    # Explicit human input for confirmation / rollback. A noninteractive
    # service must never synthesize consent; resume of an affirmed receipt
    # is also exposed, but only where durable consent already exists.
    args=sys.argv[1:]
    if args not in (["--resume"],["--confirm"],["--continue-confirmation"],["--rollback"]):
        raise SystemExit("Uso: ayusos-project-transition --resume | --confirm | --continue-confirmation | --rollback")
    etc=Path("/etc/ayusos")
    if (etc/"testing-channel.json").exists() or not (etc/"stable-channel.json").is_file():
        raise SystemExit("Canal estable inactivo o testing presente.")
    key=etc/"stable-update-public.pem"
    cfg=(etc/"stable-channel.json").read_bytes()
    identity=P.identity((etc/"release-identity.json").read_bytes())
    tx=L.StableTransaction(Path("/etc/nixos"),Path("/var/lib/ayusos"),Path("/nix/var/nix/profiles/system"),
                 Path("/run/booted-system"),Path("/proc/sys/kernel/random/boot_id"),identity)
    tx.set_trust(key,cfg)
    common=dict(machine_hash=machine())
    if args==["--resume"]:
        result=O.resume_prepare(tx,key,cfg,**common)
    elif args==["--continue-confirmation"]:
        result=O.confirm(tx,key,cfg,consent=False,**common)
    else:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise SystemExit("Se requiere una confirmación interactiva.")
        prompt=("¿Confirmar la nueva generación arrancada?" if args==["--confirm"]
                else "¿Restaurar la generación anterior para el próximo arranque?")
        if input(prompt+" Escribe SI para continuar: ")!="SI":
            raise SystemExit("Cancelado; no se modificó el sistema.")
        result=(O.confirm(tx,key,cfg,consent=True,**common) if args==["--confirm"]
                else O.rollback(tx,key,cfg,consent=True,**common))
    print(result)
if __name__=="__main__":main()
