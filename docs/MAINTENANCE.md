# Actualizaciones, mantenimiento y copias

En el sistema instalado, Calamares activa `ayusos.maintenance.enable`.
La sesión live no ejecuta actualizaciones de sistema ni de Flatpak por temporizador.

- El temporizador diario persistente consulta el canal HTTPS configurado.
  Con `autoApply` activado solo actúa con alimentación de red. Sin canal, la
  comprobación queda deshabilitada. Flatpak funciona de forma independiente.
- La preparación guarda el perfil, la generación y los dos locks y los catálogos en
  `/var/lib/ayusos/update.json`. Si falla la activación del arranque o la
  escritura del lock, restaura la generación anterior y regenera el arranque.
  El servicio `ayusos-update-recover` reconcilia una interrupción al iniciar.
  Ante cambios externos incompatibles conserva el registro y bloquea la
  limpieza. Si el cargador queda inutilizable hará falta recuperación externa.
  Esto no detecta automáticamente fallos de arranque del nuevo kernel.
- La limpieza semanal conserva ocho generaciones y elimina cierres sin raíces.
  El punto de fábrica tiene una raíz propia y queda protegido. Se serializa
  la limpieza con las actualizaciones mediante un bloqueo.
- Btrfs ejecuta scrub mensual y Snapper crea instantáneas horarias con retención
  limitada. Son puntos locales de recuperación, no copias ante pérdida del disco.
- Flatpak y Flathub están configurados. Se actualizan diariamente las
  instalaciones de sistema y las de cada usuario; solo se eliminan runtimes sin
  uso. Una actualización fallida no ejecuta su posterior limpieza.

## Destino de backup pendiente

No se puede crear una copia externa sin un destino real y sus credenciales.
El módulo Restic está preparado, pero queda desactivado hasta configurarlos.
Contraseñas y credenciales se guardan en archivos privados fuera del almacén Nix.
Después de elegir un repositorio, configurar en `/etc/nixos/ayusos-profile.nix`:

```nix
ayusos.maintenance.backup.repository = "/mnt/copias/ayusos";
ayusos.maintenance.backup.passwordFile = "/var/lib/ayusos/secrets/restic-password";
```

La ruta de ejemplo debe ser un destino externo real montado de forma persistente,
no una carpeta de la raíz del sistema. Para un servicio remoto se usa su URI
Restic y un `environmentFile` privado cuando sea necesario.

Al activarse, Restic guarda diariamente `/home` y `/etc/nixos`, aplica retención
(7 diarias, 4 semanales, 6 mensuales) y verifica parte de los datos. No incluye
copias coherentes de bases de datos de servicios que se instalen después; esos
servicios requieren sus respectivos hooks. Tampoco hay todavía una prueba
periódica de restauración de documentos ni un asistente gráfico de alta del
repositorio. El producto no debe anunciar backups externos activos sin destino.

## Configurar RC1 TESTING antes de compilar

La candidata RC1 oficial incluye en `config/testing-channel.json` la URL HTTPS
del canal y su **clave pública** PEM fijada, con secuencia mínima 1 y
`autoApply: false`. Las comprobaciones no instalan nuevas generaciones de forma
automática. Para crear una compilación propia, obtén por un medio de confianza
la clave pública de tu canal y confirma su SHA-256 con el responsable de la firma.
Mantén fuera del proyecto todas las claves privadas. El contenido del proyecto
viaja en la ISO. Un valor `null` desactiva el canal.

Desde la raíz del proyecto, define `AYUSOS_URL` con la URL HTTPS del directorio
sin barra final, `AYUSOS_PEM` con la ruta al PEM público, `AYUSOS_PIN` con el
SHA-256 hexadecimal de sus bytes exactos y `AYUSOS_MIN` con la secuencia mínima
aprobada para esa ISO. No uses la huella de un certificado TLS como PIN.

```sh
python3 - <<'PY'
import hashlib, json, os
from pathlib import Path
pem = Path(os.environ["AYUSOS_PEM"]).read_bytes()
if not pem.startswith(b"-----BEGIN PUBLIC KEY-----") or hashlib.sha256(pem).hexdigest() != os.environ["AYUSOS_PIN"]:
    raise SystemExit("Clave pública o huella incorrecta")
cfg = dict(url=os.environ["AYUSOS_URL"], publicKey=pem.decode("ascii"),
           keySha256=os.environ["AYUSOS_PIN"], minSequence=int(os.environ["AYUSOS_MIN"]),
           autoApply=False)
Path("config/testing-channel.json").write_text(json.dumps(cfg, indent=2) + "\n")
PY
```

Revisa el JSON antes de compilar las dos ediciones. La configuración queda
anclada en la generación instalada. Cambia `autoApply` a `true` solo para
equipos autorizados a preparar el siguiente arranque. Los cambios de clave,
URL o política requieren una intervención local de confianza. No se pueden
solicitar desde un manifiesto remoto.

## Servir y comprobar una entrega

El servidor debe proporcionar directamente `release.json` (máximo 256 KiB)
y `release.sig` (máximo 8 KiB), HTTP 200 con TLS válido, sin redirecciones ni
compresión de transporte. La firma binaria OpenSSL SHA-256 cubre los bytes
exactos del JSON. El plazo total de descarga es de 60 segundos. Publica ambos
archivos de forma conjunta. Una pareja incompleta se rechaza.

Usa el formato de [validación de imágenes](BUILD.md). Los campos obligatorios
`issuedAt` y `expiresAt` son segundos UNIX enteros y la vigencia máxima es
siete días. El reloj debe estar sincronizado. Incrementa `sequence` con cada
cambio, renovación o aprobación. Un aviso firmado con `approved=false` solo
requiere canal, commit, secuencia y fechas además del indicador de aprobación.
La misma secuencia solo puede volver a servir los mismos bytes. Un fallo de
red nunca provoca una instalación desde la caché. Si la actualización parte
de otra revisión se necesita una entrega compatible con la base del equipo.

El cliente solo admite el objeto firmado de Nixpkgs y `managed`, un objeto con
`packages`, `previousSha256` y `sha256`. Los hashes cubren los bytes del archivo
`config/managed-packages.json` de origen y destino, respectivamente. El destino
debe ser una lista JSON ordenada sin duplicados, sin espacios y con salto de
línea final. Solo se admiten `jq`, `ncdu`, `ripgrep` y `tree`. Por ejemplo,
`["jq","tree"]`. La CI contrasta el catálogo de ambas imágenes. El cliente
solo escribe `flake.lock` y `ayusos/config/managed-packages.json` bajo
`/etc/nixos`. La distribución de código, módulos Nix, servicios y cambios de
hardware queda fuera del canal. Conserva los ajustes locales en módulos propios.

En el sistema instalado, `sudo systemctl start ayusos-update.service` lanza
la comprobación con la política configurada. Consulta el registro con
`journalctl -u ayusos-update.service` y el último estado con
`sudo cat /var/lib/ayusos/check.json`. El cliente conserva el último par
verificado y la secuencia observada en `verified.json`. No elimines el estado
para resolver errores. Tras restaurar el sistema de fábrica vuelve a aplicar
el mínimo incluido en la imagen. No existe contador externo a ese disco.
