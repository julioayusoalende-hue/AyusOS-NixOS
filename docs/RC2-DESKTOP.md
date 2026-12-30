# AyusOS NixOS RC2 — validación del escritorio

Cambios solicitados en las pruebas de RC1 (30/12/2026). Son valores iniciales,
no políticas bloqueadas ni una migración forzada de los perfiles existentes.
El canal RC1, las ISO y sus manifiestos firmados no se modifican por este trabajo.

## Comprobaciones antes de generar la candidata

- Chromium (ambas ediciones): nuevo perfil con la muestra Aguamarina y modo
  Dispositivo. Cambiar a otra muestra y reiniciar el navegador; debe permanecer.
  Probar también el modo claro/oscuro y un perfil ya existente.
- Plasma: panel inferior de 44 px, alineado al centro, ancho completo, siempre
  visible, opacidad adaptable, flotante (panel y miniaplicaciones). Lanzador
  AyusOS y accesos Dolphin, Konsole, Chromium, Thunderbird, LibreOffice, Bazaar
  y Preferencias del sistema; bandeja, reloj y mostrar escritorio a la derecha.
  Comprobar el orden al iniciar la sesión, los iconos, que las aplicaciones
  arrancan y que los cambios manuales del usuario persisten. Probar desconexión
  y reconexión de la red durante la instalación de Bazaar. El acceso de KDE
  debe estar visible desde Live y explicar el estado si aún no está instalado;
  una vez instalado abre el Flatpak sin duplicar la entrada ni reinstalarlo.
- Animaciones de Plasma: una marca antes del extremo instantáneo (penúltima
  marca, factor 0,5), Escalar al abrir/cerrar (150 ms configurados, escala
  entrada/salida 0,80), Estirar al maximizar y entrar en pantalla completa,
  Lámpara mágica al minimizar, Apertura de ventanas al mostrar el escritorio,
  Deslizar al cambiar de escritorio virtual. Comprobar en Preferencias y en
  acción, incluyendo la posibilidad de cambiar los valores.
- Dolphin: iniciar en la carpeta personal de cada usuario; comprobar las
  pestañas, las acciones del menú contextual y la papelera de acuerdo con los
  valores solicitados. Probar con dos cuentas distintas, límite de 0,01 % y
  aviso al llenarse sin eliminar archivos de la papelera automáticamente.
  El límite se aplica a la papelera personal inicial; no modifica unidades
  extraíbles ni configuraciones existentes. Es un límite pequeño: 0,01 %
  equivale aproximadamente a 25 MB en un volumen de 256 GB.

## Puertas de publicación

1. Nix flake check, pruebas de configuración y verificación de los recursos
   originales, tanto del perfil de KDE como de Xfce.
2. Prueba gráfica Live y en instalación nueva; arranque y cierre de sesión,
   persistencia de los ajustes del usuario, aplicaciones del panel y papelera.
3. Repetir las pruebas de instalación, actualización firmada y recuperación
   en discos de laboratorio desechables. No reutilizar la evidencia firmada
   de RC1 para otra imagen.
4. Solo con nuevos hashes, evidencias y autorización, publicar la candidata
   de pruebas por separado de RC1. Mantener las ediciones estables intactas.
