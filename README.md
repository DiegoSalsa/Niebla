# Niebla

Personalización modular para Fedora 45 con KDE Plasma 6.8 y Wayland. Mantiene el escritorio flotante, el fondo de iluminación solar y la sesión de Swiftify. Los componentes propios son Qt Quick, KWin y servicios locales por D-Bus.

## Instalar y recuperar

Ejecuta desde una sesión Plasma/Wayland. El instalador comprueba las dependencias en vez de instalar paquetes del sistema. Usa Python, PySide6, PyGObject, D-Bus, KConfig 6, KRunner, KSystemStats, el módulo QML de `libksysguard` y PipeWire con `wpctl` y `pactl`. El módulo de compilación de proyectos utiliza las herramientas ya instaladas. El widget musical se conecta por MPRIS al reproductor que inicie el usuario.

```bash
./install.py check
./install.py install
./install.py install --layout --apply-appearance
```

`--layout` integra el reloj único, el centro de control y los demás elementos de Plasma en los paneles encontrados. Crea los paneles que faltan. `--empty-desktop` es una opción adicional de `--layout`. Apunta la vista de carpeta a un directorio vacío y conserva el contenido de Escritorio en su ubicación. Registra una carpeta con `--project-root /ruta/local` para que Spotlight pueda localizarla. La ruta se guarda fuera del repositorio.

`--apply-appearance` selecciona el estilo de Plasma, la paleta y la decoración Aurorae de Niebla. Si el equipo ya tiene paneles personalizados, elige voluntariamente esta opción cuando quieras seleccionar esos estilos. Reabre Plasma o vuelve a iniciar sesión si el estilo anterior continúa en caché.

## Usar

- El **centro de control** muestra CPU, memoria física usada y total, uso de GPU y la temperatura máxima de los núcleos de la CPU. Las lecturas provienen de [KSystemStats](https://github.com/KDE/ksystemstats) y se suscriben al abrir el centro. Los sensores dependen del hardware y los controladores. Una lectura que KDE no puede proporcionar aparece como «Sin lectura».
- **Meta + Espacio** abre Spotlight si la combinación está libre. Conserva los atajos nativos de KRunner. Ejemplos de consulta son `proyecto nombre`, `repo nombre`, `perfil concentración`, `portapapeles` y `niebla settings`. KRunner mantiene sus proveedores de aplicaciones, archivos, cálculos, conversiones y comandos.
- En **Niebla Settings**, los controles simples modifican el ajuste y los ajustes complejos abren el panel nativo de KDE. El perfil se puede editar y aplicar allí. El centro de control y Spotlight también lo aplican.
- El **portapapeles visual** guarda el contenido que eliges con **Guardar selección** o **Ctrl + Mayús + V** dentro de la ventana. Por defecto el historial vive en el directorio privado de la sesión. Activa la persistencia desde sus preferencias si quieres conservarlo al cerrar sesión. Se excluyen los formatos sensibles señalados por el origen y los patrones de credenciales conocidos. Una contraseña sin marca ni patrón distintivo puede parecer texto normal. Usa la captura explícita para conservar material que hayas revisado.
- El **mosaico** se activa con **Meta + Alt + T**. **Meta + Alt + F** libera la ventana activa. **Meta + Alt + R** recalcula la disposición. Cambiar de perfil puede activar o desactivar el mosaico de acuerdo con el perfil.
- El **reloj** muestra un calendario al pulsarlo. La isla usa cambios observados por el servicio del sistema, eventos de desarrollo, estados MPRIS y trabajos KDE. No sustituye el sistema de notificaciones. En un perfil con actividad deshabilitada, la cápsula sigue mostrando la hora.

## Firefox

```bash
./firefox/profile.py install
```

El script añade CSS al perfil activo o predeterminado. Aplica la paleta cuando Firefox está en modo oscuro y respeta el diseño de seguridad de la barra de direcciones. Reinicia Firefox normalmente para aplicar. uBlock Origin se instala por el proceso nativo de confirmación del navegador. El perfil, sus sesiones y el archivo de la extensión se excluyen del repositorio. [uBlock Origin en Mozilla Add-ons](https://addons.mozilla.org/firefox/addon/ublock-origin/) · [Documentación de Mozilla sobre userChrome.css](https://support.mozilla.org/kb/firefox-advanced-customization-and-configuration)

## Copias de seguridad

```bash
./install.py backup
./install.py restore NOMBRE_DE_LA_COPIA
./install.py uninstall
```

Las copias se guardan en el estado privado de la cuenta. La restauración archiva el estado actual antes de reponer los archivos gestionados y recarga Plasma. `uninstall` restaura la primera copia de la instalación. Los archivos de proyectos, las sesiones de Firefox, los datos de Swiftify y el portapapeles personal quedan fuera de estas copias.

Para revertir Firefox, cierra Firefox normalmente y ejecuta `./firefox/profile.py uninstall`. Se retira el CSS y se restauran las preferencias concretas que instaló el tema. Puedes gestionar uBlock Origin desde Firefox.

Plymouth y Plasma Login Manager se preparan de forma separada. Consulta [arranque y recuperación](docs/arranque.md). El instalador de usuario no aplica cambios privilegiados.

## Pruebas y medición

```bash
python3 -m unittest discover -s tests -v
./tools/measure.py 6 sesion_habitual
```

El informe de medición muestra CPU como porcentaje de un núcleo, memoria proporcional y tiempo de render DRM cuando el kernel expone el contador al usuario. Una celda vacía indica que el contador no estaba disponible. El valor de GPU pertenece al proceso medido.

## Proyecto

Niebla se distribuye bajo la [licencia MIT](LICENSE). Consulta el [registro de cambios](CHANGELOG.md) y la [procedencia de recursos](docs/licencias.md). El repositorio público contiene el código, la documentación y los recursos necesarios para reinstalar Niebla. Las copias de máquinas, los perfiles personales, los tokens y los historiales se guardan fuera de Git.
