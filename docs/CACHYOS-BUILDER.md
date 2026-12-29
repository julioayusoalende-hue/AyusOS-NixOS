# Compilar y probar en el equipo CachyOS

El Ryzen 5900HX con 16 GB RAM es adecuado. Reservar **60 GB libres** como mínimo
recomendado; 80 GB permite conservar más imágenes y discos de prueba.
Compilar primero y ejecutar después una VM cada vez.

## Comprobar recursos

Sin instalar ni modificar nada:

```sh
bash scripts/check-build-host.sh
```

El informe comprueba tanto el directorio de trabajo como el volumen de `/nix`,
que puede estar en una partición distinta.

El informe no incluye nombres de cuenta, IP, contraseñas ni identificadores del
hardware. Verifica espacio libre, CPU/RAM, arquitectura, Nix y acceso a KVM.

## Preparar dependencias

Estas órdenes se ejecutan voluntariamente en una terminal del sobremesa y
requieren su autorización local de administrador. No compartir contraseñas.
Primero verificar que los paquetes están disponibles en los repositorios:

```sh
pacman -Si nix qemu-desktop edk2-ovmf
```

Después instalar y arrancar el daemon de Nix:

```sh
sudo pacman -S --needed nix qemu-desktop edk2-ovmf
sudo systemctl enable --now nix-daemon.socket
```

Si `nix` no aparece en PATH, abrir una terminal nueva. Si falta acceso a KVM,
comprobar SVM en el firmware y la pertenencia al grupo `kvm`; no ejecutar QEMU
como root para eludir permisos.

## Compilar

Desde el proyecto descargado y descomprimido:

```sh
bash scripts/build-desktop.sh kde
# Después, para la otra edición:
bash scripts/build-desktop.sh xfce
```

Se limitan a dos compilaciones y cuatro cores por compilación. Las imágenes
quedan en `result-kde/iso` y `result-xfce/iso`. El script imprime sus sumas.

## Probar sin tocar discos físicos

```sh
bash scripts/run-vm.sh kde
# o
bash scripts/run-vm.sh xfce
```

Cada VM dispone de cuatro vCPU, 6 GB RAM, firmware UEFI independiente y un archivo
qcow2 de hasta 64 GB, creado en `../ayusos-vms`. No se comparten directorios ni
se exponen discos físicos. No hay puertos de entrada abiertos ni hace falta SSH.
Tras instalar, apagar y arrancar otra vez: el orden normal arranca el disco
virtual. Para volver expresamente a la ISO de recuperación:

```sh
bash scripts/run-vm.sh kde recovery
```

La restauración de fábrica seguirá bloqueada en la imagen normal. Para los
ensayos destructivos, habilitar la opción experimental solo en una imagen de
pruebas conforme a [FACTORY-RESET.md](FACTORY-RESET.md). Los comandos simulados
unitarios no sustituyen esa validación.
