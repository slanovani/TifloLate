# Historial de cambios

## 0.1.2 — Foco accesible al cambiar de página

- Anunciar el destino del foco y la posición global de la cadena al cambiar de página con JAWS o NVDA.
- Cargar las cadenas antes de restaurar el foco; conservar el campo de traducción al avanzar o retroceder entre cadenas de páginas distintas.
- Evitar anuncios de páginas antiguas si se sigue navegando y mantener la lectura nativa de las flechas.

## 0.1.1 — Corrección de empaquetado para Windows

- Validar los nombres originales del ZIP, incluso cuando Python normaliza las barras en Windows.
- Empaquetado con rutas ZIP portables y validación del ZIP generado en el flujo de compilación.
- Sustituye a la publicación 0.1.0, cuyo primer intento de compilación no superó una prueba en Windows.

## 0.1.0 — Primera versión estable

- Comprobación de actualizaciones al iniciar y desde el menú Ayuda.
- Preferencias persistentes para incluir versiones preliminares o desactivar la comprobación automática.
- Diálogo accesible con notas de la nueva versión y aceptación explícita de la instalación.
- Descarga HTTPS con validación de tamaño, SHA-256 y estructura del ZIP.
- Actualizador independiente que espera al cierre, conserva un respaldo e intenta restaurarlo si falla la instalación o el lanzamiento.
- Protección de borradores pendientes: se exige guardarlos antes de actualizar.
- La sesión recordada permanece en el almacén de credenciales o DPAPI, fuera de la carpeta de instalación.
- 78 pruebas automatizadas; la actualización real entre versiones compiladas queda pendiente de validación práctica.

## 0.1.0 beta 5 — Primera publicación preliminar

- Edición de varias cadenas sin guardar cada una; Ctrl+S envía los borradores del componente e idioma activos.
- Contador de traducciones confirmadas y resumen accesible de errores parciales.
- Corrección del formato de credenciales Unicode de Windows; alternativa cifrada con DPAPI.
- Navegación accesible: posición global, original y traducción en la lista, sin volver a seleccionar innecesariamente el elemento enfocado.
- Atajos directos para lista y campo de traducción, navegación por cadenas y páginas.
- Control de sesión, conexión mediante clave API, búsqueda, formas plurales y modo demostración.
- 64 pruebas automatizadas; queda pendiente validar el ejecutable y la accesibilidad real en Windows.

Esta publicación reúne los avances de las cinco betas de desarrollo. No se presenta como versión estable.
