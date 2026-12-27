# Historial de cambios

## 0.2.1 — Navegación por iniciales y posición accesible

- Con el foco en la lista, pulsa una letra o número para saltar a la siguiente cadena cuyo texto original comienza por ese carácter. Las coincidencias se recorren de forma circular dentro de la página.
- Se separa el texto visual del nombre accesible: el original, la traducción y el estado se muestran sin numeración; el lector de pantalla sigue recibiendo la posición global.
- Se conserva el anuncio nativo de las flechas y del salto por iniciales, sin agregar una segunda notificación por cada selección.
- F8 conserva la consulta explícita de la posición y del rango de la página.

## 0.2.0 — Primera versión estable en C#

- Migración completa del cliente y su actualizador a C# con Windows Forms y .NET 10.
- Distribución Windows x64 autónoma, sin instalación de Python ni .NET.
- Conservación de la API Weblate, borradores, guardado por lotes, búsquedas, plurales, atajos, paginación accesible y modo demostración.
- Notificaciones mediante el puente JAWS cuando está disponible y UI Automation de Windows; lectura nativa de la lista.
- Conservación del almacén de sesión y las preferencias de actualización de la versión anterior.
- Paquete compatible con el formato del actualizador de Python 0.1.2 y el de C#.
- La beta fue probada satisfactoriamente por el usuario. El código Python anterior sigue disponible en la etiqueta v0.1.2.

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
