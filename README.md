# TifloLate

Cliente de escritorio no oficial para [Weblate](https://weblate.org/), diseñado para trabajar con lectores de pantalla en Windows. Está desarrollado en Python con controles nativos de wxPython. No requiere un navegador para traducir.

**Versión estable: 0.1.2.** Las pruebas reales con lectores de pantalla y distintos servidores siguen siendo especialmente bienvenidas.

## Descargar y comenzar

En la sección [Releases](https://github.com/slanovani/TifloLate/releases) encontrarás las versiones disponibles. Para migrar desde una beta anterior, descarga esta versión una vez de forma manual. Si está disponible el paquete de Windows x64, extrae todo el ZIP y abre `TifloLate.exe`. Conserva todos los archivos de la carpeta: el ejecutable necesita sus dependencias. El binario no está firmado digitalmente.

También puedes ejecutar el código fuente:

1. Descarga y extrae el código de la release.
2. Instala [Python 3.12 de 64 bits](https://www.python.org/downloads/windows/) (3.11 también es una opción).
3. Ejecuta `iniciar.bat`. En la primera ejecución prepara el entorno y descarga las dependencias.
4. Pulsa **Ctrl+D** para probar el modo de demostración, o **Ctrl+L** para conectarte a tu servidor Weblate.

Para iniciar sesión necesitas la URL base del servidor Weblate (incluido el subdirectorio, si lo usa) y una clave API de tu cuenta. Si te autenticas en Weblate con GitHub, obtén la clave API desde tu perfil de Weblate; no introduzcas tu contraseña de GitHub en TifloLate.

## Características

- Lista de cadenas con posición global, estado, texto original y traducción. Navegación por teclado y paginación.
- Edición de cadenas simples y plurales; filtros y búsqueda mediante la API REST de Weblate.
- Borradores en memoria: traduce varias cadenas y guarda todos los cambios del componente e idioma actuales con Ctrl+S.
- Resumen de guardado confirmado mediante el lector compatible activo, o diálogo nativo, incluyendo resultados parciales y errores.
- Sesión opcionalmente recordada con el Administrador de credenciales de Windows o cifrado DPAPI asociado al usuario. Nunca se escribe el token en texto plano.
- Modo demostración sin conexión.
- Actualizador integrado desde GitHub, canal estable por defecto, con comprobación de integridad SHA-256, confirmación accesible y respaldo de la carpeta anterior.

## Actualizaciones

Al iniciar se comprueba en segundo plano si GitHub dispone de una versión posterior compatible. También puedes elegir **Ayuda > Buscar actualizaciones**; en **Ayuda > Preferencias de actualización** puedes desactivar la comprobación inicial o incluir versiones preliminares.

El programa muestra las notas de la versión antes de descargar. Guarda todas las cadenas pendientes y cierra otras instancias antes de aceptar. La descarga utiliza HTTPS y comprueba tamaño y SHA-256 contra los metadatos del repositorio oficial. Si la descarga carece de esos datos o no existe un paquete compatible, no se instala.

El actualizador solo reemplaza las instalaciones portátiles completas de TifloLate para Windows, con su archivo de versión y ejecutable auxiliar. Trabaja en una carpeta temporal contigua, espera al cierre del programa, conserva la carpeta anterior con sufijo `-respaldo-` y abre la nueva. Si falla el reemplazo o el lanzamiento, intenta restaurar la copia anterior. Puedes borrar manualmente el respaldo y la carpeta temporal una vez que confirmes que todo funciona. No se eliminan credenciales ni preferencias de Windows. Instala en una carpeta de tu usuario con permisos de escritura y evita guardar documentos ajenos dentro de la carpeta de TifloLate.

Si ejecutas el código fuente o una instalación que no admite actualización automática, se ofrece abrir la página de la release para descargarla manualmente. Los ejecutables no tienen firma Authenticode; la comprobación de integridad depende de la cuenta y los archivos publicados por GitHub.

## Atajos principales

| Atajo | Acción |
|---|---|
| Ctrl+L | Conectar o desconectar |
| Ctrl+O | Abrir otra traducción |
| Ctrl+D | Modo demostración |
| F6 o Alt+1 | Enfocar la lista de cadenas |
| F7 | Enfocar el original |
| F9 o Alt+2 | Enfocar la traducción |
| Ctrl+AvPág / Ctrl+RePág | Cadena siguiente / anterior sin guardar |
| Ctrl+Mayús+AvPág / Ctrl+Mayús+RePág | Página siguiente / anterior |
| Ctrl+Alt+AvPág / Ctrl+Alt+RePág | Forma de traducción siguiente / anterior |
| Ctrl+S | Guardar todos los borradores |
| Ctrl+Enter | Guardar todos y avanzar si no hubo errores |
| F5 | Aplicar filtro / recargar |
| F8 | Consultar estado y cambios pendientes |
| F1 | Ayuda |

Al cambiar de página, JAWS o NVDA reciben un anuncio de la ubicación global del foco. La navegación con flechas sigue usando el control nativo.

Los borradores se mantienen únicamente en memoria. Guarda antes de salir o cambiar de traducción. Los envíos se realizan por unidad mediante la API; el lote no constituye una transacción atómica de Weblate.

## Desarrollo y pruebas

Para compilar en Windows, ejecuta `compilar_exe.bat`. La salida será `dist\TifloLate\TifloLate.exe`, con sus dependencias. GitHub Actions también puede compilar y adjuntar un ZIP de Windows x64 al publicar una release.

Ejecuta las pruebas automatizadas desde la raíz:

```console
python -m unittest discover -s tests -v
```

Las pruebas automatizadas incluyen la API, los borradores, las sesiones, la navegación accesible y el actualizador (integridad, formato del ZIP, selección de versiones y restauración). Las pruebas de interfaz, de lectores de pantalla y de credenciales utilizan simulaciones. La actualización real entre dos versiones compiladas y el comportamiento de JAWS y NVDA requieren validación práctica.

Para instrucciones completas, solución de problemas, otros atajos y pruebas de accesibilidad, consulta [LEEME.txt](LEEME.txt).

## Colaborar

Usa **Issues** para sugerencias, errores y resultados de pruebas, y las pull requests para cambios de código. Al informar un problema, indica la versión, sistema operativo, lector de pantalla y pasos para reproducirlo. No adjuntes claves API ni traducciones privadas.

TifloLate es un proyecto independiente, no afiliado oficialmente con Weblate.
