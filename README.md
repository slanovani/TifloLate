# TifloLate

Cliente de escritorio no oficial para [Weblate](https://weblate.org/), diseñado para trabajar con lectores de pantalla en Windows. Está desarrollado en Python con controles nativos de wxPython. No requiere un navegador para traducir.

**Versión actual: 0.1.0 beta 5.** En desarrollo; las pruebas reales con lectores de pantalla y distintos servidores son especialmente bienvenidas.

## Descargar y comenzar

En la sección **Releases** del repositorio encontrarás las versiones disponibles. Si está disponible el paquete de Windows x64, extrae todo el ZIP y abre `TifloLate.exe`. Conserva todos los archivos de la carpeta: el ejecutable necesita sus dependencias. El binario no está firmado digitalmente.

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

Los borradores se mantienen únicamente en memoria. Guarda antes de salir o cambiar de traducción. Los envíos se realizan por unidad mediante la API; el lote no constituye una transacción atómica de Weblate.

## Desarrollo y pruebas

Para compilar en Windows, ejecuta `compilar_exe.bat`. La salida será `dist\TifloLate\TifloLate.exe`, con sus dependencias. GitHub Actions también puede compilar y adjuntar un ZIP de Windows x64 al publicar una release.

Ejecuta las pruebas automatizadas desde la raíz:

```console
python -m unittest discover -s tests -v
```

Las 64 pruebas automatizadas de esta beta pasaron en un entorno Linux; las pruebas que ejercitan las integraciones de Windows y lectores de pantalla utilizan simulaciones. Aún es necesario verificar el ejecutable y los mecanismos de almacenamiento reales en Windows con JAWS y NVDA.

Para instrucciones completas, solución de problemas, otros atajos y pruebas de accesibilidad, consulta [LEEME.txt](LEEME.txt).

## Colaborar

Usa **Issues** para sugerencias, errores y resultados de pruebas, y las pull requests para cambios de código. Al informar un problema, indica la versión, sistema operativo, lector de pantalla y pasos para reproducirlo. No adjuntes claves API ni traducciones privadas.

TifloLate es un proyecto independiente, no afiliado oficialmente con Weblate.
