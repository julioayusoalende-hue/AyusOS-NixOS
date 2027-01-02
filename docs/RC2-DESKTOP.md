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
- Xfce: panel único inferior de 44 px, ancho completo, siempre visible;
  lanzador AyusOS y tareas por iconos (Docklike), accesos Thunar, Terminal de
  Xfce, Chromium, Thunderbird, LibreOffice, Bazar y Preferencias; bandeja,
  sonido, reloj con fecha y mostrar escritorio a la derecha. Los indicadores
  de red y Bluetooth usan 22 px y el tema reduce únicamente el icono de
  audio, conservando el tamaño de los lanzadores (32 px). Un pequeño separador
  nativo independiente, removible desde preferencias del panel, compensa la
  anchura de la bandeja inicial para centrar los accesos. Su anchura de 190 px
  se escala con el tamaño del panel y puede ajustarse con la propiedad
  Xfconf `width-at-44`; si aparecen más indicadores, el centrado puede variar.
  No se modifica Xfce ni se imita el efecto flotante de Plasma mediante scripts. Verificar los siete accesos y el diálogo GTK de
  Bazar en Live y en una cuenta nueva, cambio manual y persistencia al reiniciar;
  comprobar que una cuenta existente no pierde su disposición.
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

## Automatización y entrega firmada

- `auto-update` (ambas ediciones): mismo canal dedicado y clave pública fijada;
  nada se instala con manifiesto pendiente, expirado, firma incorrecta, canal
  de RC1 o base incompatible. Si hay una entrega RC2 aprobada y compatible,
  preparar una generación en alimentación de red, sin activar servicios ni
  reiniciar el equipo. Comprobar que se conserva la generación arrancada,
  que un corte durante la transacción se recupera, que el usuario puede
  desactivar la preparación automática y que la consulta sigue funcionando
  sin corriente alterna sin aplicar cambios. Nunca usar clave de producción
  para probar una aprobación ficticia.
- `notification` (ambas): mostrar avisos nativos sin repetir el mismo evento,
  distinguir actualización preparada de instalada tras el arranque, comprobar
  los estados pendiente, error y actual. Ofrecer reiniciar o posponer sin
  forzar bloqueo, guardar trabajo ni interrumpir sesión; verificar que
  ignorar/cancelar no reinicia. Probar actualización preparada y reinicio real
  exclusivamente en VM desechable y comprobar que el aviso desaparece.
- `external-backup` (ambas): sin destino no se ejecuta. Elegir un segundo disco
  desechable, verificar identidad, cifrado, copia y restauración real de un
  documento de ensayo en ubicación alternativa. Desmontar/sustituir el disco
  y verificar fallo seguro sin escritura en el sistema principal. Comprobar
  permisos de credenciales, retención y notificación/diagnóstico de fallo.

## Límites deliberados de la candidata

La RC2 no instala de forma automática código arbitrario ni reemplaza los módulos
locales de RC1. La migración entre candidatas, las futuras funciones propias y
los saltos de rama mayor necesitan un mecanismo firmado de migración que se
pruebe por separado antes de una edición estable. Restic incluye una guía gráfica
de estado y configuración; la primera alta del montaje y del destino exige
confirmación administrativa. No se afirma que un usuario tenga copias externas
hasta verificar su primer backup.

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
