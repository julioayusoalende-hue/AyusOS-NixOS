# Estado de validación · RC2 en preparación

La versión pública anterior, **RC1 TESTING**, fue validada con 20 pruebas en
máquinas virtuales UEFI, diez por escritorio. Sus dos imágenes y manifiestos
permanecen intactos. RC1 no es estable; no se transfiere su evidencia a RC2.

La rama de trabajo RC2 parte del mismo `flake.lock` (NixOS 26.11), con las
preferencias de escritorio solicitadas y tres ampliaciones de mantenimiento:
preparación de actualizaciones firmadas, avisos y reinicio opcional, y copias
externas Restic configurables. El canal RC2 requiere una aprobación nueva y
separada; no existe una aprobación de producción para estas imágenes.

La evaluación Nix de ambos perfiles y las pruebas de las recetas, recursos,
transacciones de actualización, notificaciones, credenciales y restauración de
un documento de ensayo con Restic se ejecutan sin modificar el sistema anfitrión.
Las pruebas automatizadas no sustituyen el arranque, la instalación y las
comprobaciones gráficas reales de ambas ISO.

Antes de distribuir RC2 deben completarse las pruebas y evidencias específicas
listadas en [BUILD.md](BUILD.md) y [RC2-DESKTOP.md](RC2-DESKTOP.md). No se
considera validado un destino de backup remoto, hardware físico no probado ni
la migración automática desde RC1. La recuperación de fábrica exige una copia
externa previa y los avisos de pérdida de cuentas añadidas se mantienen.
