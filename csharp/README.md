# TifloLate — migración a C#

Versión estable 0.2.1, **Windows Forms / .NET 10**, para Windows x64.
Cliente de escritorio en C#, tras las pruebas de la primera versión estable por el usuario.
La versión Python queda disponible en la etiqueta v0.1.2 y en el historial.

## Compilar y probar

Instala el SDK .NET 10 en Windows y ejecuta desde esta carpeta:

```powershell
dotnet run --project Tests/TifloLate.Tests.csproj -c Release
dotnet run --project App/TifloLate.csproj -c Release
```

El flujo de GitHub Actions compila las dos aplicaciones autónomas, sin requerir
Python ni la instalación de .NET en el equipo del usuario. El script de pruebas
comprueba API, borradores, paginación, conflictos, guardado, sesión, preferencias,
validación de ZIP y recuperación si falla el inicio del programa actualizado.
El ejecutable admite `--smoke-test` para comprobar la lógica del formulario
sin realizar conexiones.

## Funciones preservadas

- Conexión a cualquier servidor Weblate por HTTPS y clave API; selección accesible
  de proyecto, componente e idioma, con búsqueda; desconexión y modo demostración.
- La sesión conserva el nombre de credencial WinCred y el respaldo DPAPI de la
  versión Python (mismo usuario de Windows). No almacena tokens en texto plano.
- Lista nativa con texto visual sin posiciones y nombre accesible con posición global, salto circular por letra o número inicial del original, estado, texto original y traducción, incluso
  plurales; contexto, notas, validaciones y filtros. Protección de estados de
  aprobación y solo lectura.
- Borradores por componente e idioma, persistentes entre páginas y filtros
  durante la sesión; guardado masivo con Ctrl+S, resultado por unidad, conflictos,
  confirmación de borrado y protección antes de cerrar/cambiar de traducción.
- Ctrl+AvPág/RePág: cadena siguiente/anterior. Ctrl+Mayús+AvPág/RePág: página
  siguiente/anterior. F6 o Alt+1 lista, F7 original, F8 estado, F9 o Alt+2 edición,
  Ctrl+Alt+AvPág/RePág formas plurales, Ctrl+Enter guardar todo y avanzar, F5
  filtrar/recargar, Ctrl+L conectar/desconectar, Ctrl+O abrir, Ctrl+D demostración.
- Notificaciones accesibles de Windows (UI Automation) y puente JAWS cuando
  está disponible; no se emite aviso manual al recorrer la lista con flechas.
- Actualizador compatible con el ZIP de Python: misma estructura, nombre,
  versión, digest SHA-256 publicado por GitHub, validación de tamaño/rutas,
  comprobación de versiones estables o preliminares, respaldo y recuperación.
  El paquete se valida también con el actualizador Python 0.1.2. Los paquetes
  preliminares solo se ofrecen a quienes activan ese canal.

## Instalación y actualización

En una instalación portátil de TifloLate 0.1.2, 0.2.0-beta.1 o 0.2.0, guarda los
borradores y elige Ayuda > Buscar actualizaciones. De forma alternativa,
descarga el ZIP oficial, extrae todo su contenido y abre TifloLate.exe.
No se requiere Python ni instalar .NET. No debe ejecutarse desde el ZIP.

Las credenciales guardadas y preferencias pertenecen al usuario de Windows,
no a la instalación; C# usa el mismo almacén que Python. Desconectar u olvidar
la sesión en cualquiera de las versiones también elimina la sesión recordada
para la otra. Cierra otras instancias antes de actualizar.

El actualizador comprueba tamaño, SHA-256 y estructura del paquete; conserva
la instalación anterior e intenta restaurarla si falla el reemplazo o arranque.
Los ejecutables no están firmados con Authenticode.
