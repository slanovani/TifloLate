# TifloLate — migración a C#

Versión preliminar 0.2.0-beta.1, **Windows Forms / .NET 10**, para Windows x64.
La versión estable en Python permanece intacta en la rama principal mientras se
valida el nuevo cliente con lectores de pantalla.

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
- Lista nativa con posición global, estado, texto original y traducción, incluso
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
  La prueba real de voz y braille queda pendiente.
- Actualizador compatible con el ZIP de Python: misma estructura, nombre,
  versión, digest SHA-256 publicado por GitHub, validación de tamaño/rutas,
  comprobación de versiones estables o preliminares, respaldo y recuperación.
  La prueba real de actualización Python -> C# deberá hacerse antes de publicar
  como estable. Los paquetes preliminares no se ofrecen a usuarios del canal estable.

## Instalación de prueba

Extrae el ZIP de Windows en **una carpeta nueva**; no sobrescribas la instalación
estable. Cierra la aplicación Python antes de probar C# para evitar dos clientes
usando la misma sesión. Desconectar u olvidar sesión en C# afecta también a la
sesión recordada de Python, intencionalmente: ambas utilizan el mismo almacén.
