# Niebla

[English](README.md) · [Galería](docs/gallery.md) · [Vídeo de 60 segundos](docs/gallery.md#60-second-demo) · [Compatibilidad](README.md#compatibility) · [Mediciones](docs/benchmarks.md)

Personalización modular para Fedora 45 con KDE Plasma 6.8 y Wayland. Mantiene el escritorio flotante, el fondo de iluminación solar y la sesión de Swiftify. Los componentes propios son Qt Quick, KWin y servicios locales por D-Bus.

![Escritorio Niebla de día, con una bandada cruzando el cielo, y de noche, con la luna y una estrella fugaz](docs/media/niebla-dia-y-noche.gif)

Las fases de día y noche de **Niebla · Horas** capturadas en el escritorio real. El fondo usa el mismo paisaje y ajusta su iluminación al horario solar de tu ciudad.

Niebla se probó en Fedora KDE 45 con Plasma 6.8 y Wayland. Arch ofrece esa versión y está pendiente de prueba. Las versiones indicadas de Kubuntu y Debian quedan por debajo del requisito. Consulta la [tabla de compatibilidad](README.md#compatibility) y los [datos brutos de CPU, memoria y batería](docs/benchmarks.md).

## Instalación manual rápida

Desde Konsole, en una sesión Plasma con Wayland, ejecuta estos comandos con tu usuario habitual. El instalador comprueba las dependencias, pide confirmación y crea un respaldo antes de aplicar la apariencia y los paneles.

```bash
git clone --depth 1 https://github.com/DiegoSalsa/Niebla.git
cd Niebla
./install.py setup --empty-desktop
```

`--empty-desktop` deja el escritorio despejado y conserva los archivos de Escritorio en su ubicación. Omite la opción si prefieres verlos. Consulta la [lista de dependencias para Fedora](docs/install.md#fedora-dependencies), la [configuración de ciudad](docs/install.md#city-and-weather) y la [guía de música y Spotify Connect](docs/install.md#music-and-spotify-connect). Más abajo están la [instalación por componentes](#instalar-y-recuperar) y las [instrucciones de recuperación](#copias-de-seguridad).

## Niebla Link 1.2 · Escritorio compartido

El módulo opcional conecta equipos Linux en la misma red local. Permite emparejarlos, enviar texto del portapapeles y archivos, consultar CPU, RAM y GPU, sincronizar ajustes de Niebla, abrir una terminal remota en Konsole, continuar proyectos y encender equipos compatibles con Wake-on-LAN. La versión 1.2 añade teclado y puntero compartidos, un editor de pantallas y audio bidireccional mediante PipeWire. Las capacidades están sujetas a permisos por equipo. [Instalación y uso de Niebla Link](docs/niebla-link.md)

## Instala Niebla con tu agente

**Copia el bloque completo y pégalo en un agente con acceso a tu equipo y a tu sesión gráfica.** Incluye el escritorio de Niebla 1.4, el clima y el horario solar de tu ciudad, las herramientas de desarrollo, Firefox, la música y el arranque opcional. El agente ejecuta, comprueba y documenta el resultado en una sola intervención. Tú decides sobre las autorizaciones de administrador, las cuentas y el reinicio.

[Instalación manual](#instalar-y-recuperar) · [Recuperación](#copias-de-seguridad)

```text
Quiero que instales Niebla en mi equipo y lo dejes listo para trabajar. Actúa como administrador de Fedora y especialista en KDE Plasma. Trabaja sobre mi sesión gráfica real y completa las etapas en esta intervención. Usa la terminal, los servicios de KDE y la interfaz gráfica cuando corresponda. Una instalación correcta se demuestra con pruebas y una sesión utilizable.

FUENTE Y MÉTODO

- El proyecto canónico es https://github.com/DiegoSalsa/Niebla. Lee README.md, README.es.md, install.py, docs/arranque.md y docs/licencias.md de la revisión que vas a usar. Usa la última etiqueta estable compatible, a partir de v1.4.0 para aplicar la atmósfera nueva, el clima local y el seguimiento de proyectos. Registra el tag y el SHA. Usa un checkout limpio e independiente de mis proyectos. Si ya existe una instalación, detecta su versión y evita duplicar paneles, widgets, clientes y servicios.
- La referencia es Fedora 45 con KDE Plasma 6.8 sobre Wayland, en un Galaxy Book4 con Intel y PipeWire. Confirma mi distribución, Plasma, KWin, Qt, Wayland, GPU, paneles, escalado y gestor de inicio antes de aplicar. En otro entorno, comprueba primero cada componente. Conserva mi distribución y mi entorno. Si te falta acceso al host real, explica el bloqueo antes de tocar otra máquina o presentar pruebas de un entorno aislado.
- Trabaja por etapas y sigue con todo lo independiente si aparece un bloqueo. Solicita solo decisiones reales y agrupa las autorizaciones cuando puedas. Los cambios de administrador, los cambios destructivos, el cierre de mi sesión y el reinicio necesitan autorización explícita. Haz el inicio de sesión, OAuth, 2FA o la aprobación de sudo conmigo en la interfaz oficial del equipo. Las contraseñas, claves y tokens van directamente al proveedor o al almacén local, jamás al chat, a Git, a registros ni a capturas.
- Protege Windows y cualquier volumen ajeno a Fedora. Mantén intactos sus particiones y archivos, EFI, GRUB, Secure Boot, cifrado, SELinux, firewall y las actualizaciones de seguridad. Conserva mis datos, proyectos, extensiones, marcadores, sesiones, credenciales, asociaciones de archivos y cuentas. Emplea fuentes oficiales o upstream identificado con versión y verificación de integridad. Revisa lo que vas a ejecutar antes de darle permisos. Usa los componentes Qt/QML nativos de Niebla y los servicios de KDE para el escritorio.

1. INVENTARIO Y RESPALDO

Inspecciona de forma no destructiva el kernel, las sesiones, los controladores, el almacenamiento, las dependencias, la energía y los servicios que afectan a este equipo. Registra qué funciona y el estado inicial. Comprueba los sensores, el audio, el brillo, la suspensión y, si es un portátil, qué expone su controlador para la batería. Las teclas, la tapa y el touchpad se verifican físicamente solo cuando corresponda.

Antes de escribir, crea un respaldo privado y fechado de toda configuración que vayas a tocar. Ejecuta ./install.py backup para lo gestionado por Niebla. Incluye por separado las configuraciones fuera de su manifiesto, por ejemplo Dolphin, Konsole, Firefox, VS Code y los ajustes de resolución de paneles. Registra archivo, cambio, respaldo y reversión. Haz copias selectivas y deja las credenciales en sus almacenes originales. Confirma que el manifiesto de recuperación y los archivos están disponibles. En un portátil aplica ajustes de consumo solamente con evidencia y compatibilidad del hardware. Deja el perfil Equilibrado y conserva el umbral de carga, salvo que yo autorice cambiarlo tras comprobar su soporte.

2. INSTALACIÓN Y ACABADO DE KDE

Ejecuta ./install.py check. Identifica con el gestor de paquetes los paquetes que falten, incluidos PySide6, PyGObject, KSystemStats, libksysguard QML, KRunner, KConfig y las herramientas PipeWire. Reutiliza las versiones funcionales que ya existan. Cuando el chequeo pase, ejecuta ./install.py install --layout --apply-appearance como mi usuario y con los directorios XDG de mi sesión gráfica. Añade --empty-desktop para reproducir el escritorio despejado con una vista vacía que conserve todos los archivos reales. Registra con --project-root solo una carpeta de proyectos que ya exista y sea la que uso. Recarga únicamente los componentes necesarios tras guardar el trabajo y con el respaldo a mano.

La instalación base monta los módulos. Completa el acabado en la sesión real con las interfaces admitidas por mi versión de Plasma. Consulta https://develop.kde.org/docs/plasma/scripting/api/ y busca paneles por pantalla, posición, alineación y applets. Los IDs locales cambian entre equipos.

- Arriba van tres cápsulas flotantes, translúcidas y ajustadas a su contenido. A la izquierda quedan el lanzador, el indicador de escritorios con puntos y Proyectos · Niebla. En el centro queda un solo reloj con fecha, calendario e isla integrada. A la derecha quedan la bandeja, la conectividad, el volumen, la batería, el centro de control y Clima · Niebla. Agrupa los secundarios en el desplegable de la bandeja. Usa unos 34 px de alto como referencia a escala 1×. Comprueba que las cápsulas cambian de matiz con la fase del paisaje y dejan accesibles los botones de una ventana maximizada.
- Abajo va un dock nativo centrado, flotante, redondeado y separado visualmente del borde, de unos 64 px a escala 1×. Debe ceder el espacio cuando una ventana se superpone y volver al mostrar el escritorio o acercar el puntero. Usa el gestor de tareas de solo iconos, miniaturas, indicadores activos, agrupación y ventanas visibles de todos los escritorios. Verifica que el realce de Niebla haga crecer suavemente el icono al pasar el cursor en Plasma compatible y que vuelva a su tamaño al salir. Fija Firefox, Dolphin, el editor, Konsole y el reproductor si existe. Adapta tamaños y anclajes a mi escalado y pantallas.
- Usa el estilo Niebla · Crepúsculo, la paleta oscura ciruela y la decoración Aurorae Niebla. De izquierda a derecha quiero cerrar en rojo, minimizar en amarillo y maximizar en verde. Conserva el área de redimensionamiento, los bordes sutiles, las sombras y la Lámpara mágica. Armoniza Qt y GTK. Usa las carpetas lavanda de Niebla · Crepúsculo. Para los demás iconos hereda de Colloid Dark si está instalado o de Breeze oscuro. Mantén transiciones breves, el efecto de escala y el deslizamiento entre escritorios. Deja apagado el cubo.
- Usa Niebla · Horas para el mismo paisaje de amanecer, día, atardecer y noche. De día se ven aves y de noche debe desaparecer el disco solar. Verifica las estrellas fijas y fugaces, la fase lunar aproximada, la niebla de amanecer, los vuelos ocasionales y las luces de ciudad al atardecer. Conserva los reflejos y la pausa de las animaciones con batería, pantalla completa o una ventana maximizada. Comprueba la pantalla de bloqueo nocturna con reflejos y el reloj nativo.
- Configura el clima y el horario solar para mi ciudad. Usa la ciudad que ya te indiqué y pregunta por ciudad y país solo si faltan datos o hay varias coincidencias. Busca las coordenadas públicas del centro urbano con una fuente como https://open-meteo.com/en/docs/geocoding-api. Usa la zona horaria de mi sesión para el fondo y escribe las mismas coordenadas en Latitud y Longitud de Niebla · Horas con el horario Solar y Atmósfera en Automática. Configura $XDG_CONFIG_HOME/niebla/weather.json, o ~/.config/niebla/weather.json si la sesión no define esa variable. Guarda los campos enabled=true, city con el nombre confirmado y latitude y longitude como números. Usa el directorio de configuración que lee mi sesión de Plasma. Conservo la elección de activar el pronóstico en red. Si prefiero evitarlo o la ciudad queda pendiente, deja la consulta desactivada y continúa con los demás ajustes. El horario fijo también está disponible si prefiero prescindir de las coordenadas.
- Abre el widget de clima y confirma el nombre de mi ciudad, la temperatura y el pronóstico de tres días de Open‑Meteo. Comprueba que el fondo recibe ese mismo pronóstico y activa la lluvia al llover. Si el tiempo está seco, usa Vista previa de lluvia para probar la escena y devuelve Atmósfera a Automática. Si el proveedor falla, informa el estado real y conserva el ciclo de luz y las vistas previas disponibles.

3. FUNCIONES Y ERGONOMÍA

- Valida el centro de control con Wi-Fi, Bluetooth, volumen, brillo, batería, perfiles energéticos, luz nocturna, No molestar, multimedia y temporizadores. Prueba sin desconectar la red necesaria para seguir trabajando. Comprueba lecturas reales de CPU, RAM usada y total, GPU y temperatura de CPU mediante KSystemStats. Si un sensor carece de lectura válida, conserva «Sin lectura» y explica el motivo. Confirma que la suscripción termina al cerrar el panel.
- Comprueba que la isla existente se expande con cambios de pista, audio, brillo, batería, cargador, temporizadores, descargas o tareas de desarrollo y regresa al reloj. Verifica las notificaciones flotantes con fondo ciruela y sombra suave usando una notificación de prueba. Conserva las notificaciones críticas. Prueba Spotlight con Meta + Espacio si está libre, o conserva el atajo de KRunner existente y anótalo. Valida una aplicación, un archivo, un cálculo, una configuración y un proyecto. Prueba el portapapeles con texto, una imagen y un secreto ficticio. Deja la captura explícita, los filtros de privacidad y la persistencia apagada.
- Abre Proyectos · Niebla y comprueba la rama Git y los puertos de servicios iniciados con niebla-run. Usa un proyecto de prueba y un servidor que escuche solo en localhost. Comprueba que la isla muestra la tarea en curso, actualiza el porcentaje que el proceso reporta mediante niebla-run --report y vuelve al reloj al terminar. Si la tarea carece de un porcentaje, conserva el progreso indeterminado. Detén el servidor temporal al concluir.
- Abre Niebla Settings y comprueba los perfiles Cotidiano, Desarrollo, Concentración y Ahorro. Deja Cotidiano, el mosaico opcional apagado y los controles nativos funcionales. Prueba Meta + Alt + T y confirma que recupera la disposición flotante al salir. Configura tres escritorios, Alt + Tab entre ellos, ajuste de ventanas a los bordes con Meta + flechas, Meta + E para Dolphin y elección intuitiva de minimizar, mover y redimensionar. Verifica los gestos nativos de escritorios y vista general. Si el touchpad lo admite, prueba el pellizco de tres dedos para mostrar y recuperar el escritorio sin conflictos.
- En Dolphin conserva Lugares y deja doble clic para abrir, vista de detalles, carpetas primero, barra de ruta, botón Subir y navegación con Alt + flechas. Ajusta idioma, formato, teclado y zona a mis preferencias. es_CL y America/Santiago son la referencia visual. Si uso Android, prueba KDE Connect con mi dispositivo en una red de confianza y acepta el emparejamiento conmigo.

4. FIREFOX, DESARROLLO Y MÚSICA

- Firefox. Identifica el perfil que realmente uso. Respalda solo los archivos afectados y aplica ./firefox/profile.py install. Conserva Gecko, mis perfiles, sesiones y seguridad. Instala uBlock Origin de Raymond Hill desde https://addons.mozilla.org/firefox/addon/ublock-origin/ mediante la confirmación nativa. Reinicia Firefox normalmente cuando mi trabajo esté guardado. Comprueba pestañas, paleta y nueva pestaña limpia en ese perfil, más el estado activo del complemento.
- Desarrollo. Conserva mi editor e instalaciones existentes. Prepara Git, GitHub CLI, VS Code, Node.js LTS, pnpm, PostgreSQL, Docker y Compose, y las herramientas de Vercel y Supabase que falten. Consulta las fuentes oficiales, incluido https://docs.docker.com/engine/security/rootless/ para Docker rootless. Usa servicios bajo demanda, puertos locales de prueba y dependencias por proyecto. Conserva la identidad de Git, llaveros, SSH, dotfiles y proyectos existentes. Coordina VS Code y su terminal con Konsole, Noto Sans Mono y la paleta del repositorio. Comprueba Proyectos · Niebla y una tarea con niebla-run. En un proyecto desechable, ejecuta la comprobación de tipos, una compilación Next.js/React, la validación y generación de Prisma, SELECT 42 en PostgreSQL y una prueba local de Docker Compose. Prueba los CLI de Vercel y Supabase localmente. Los despliegues y operaciones sobre proyectos remotos quedan fuera de esta instalación.
- Música. Primero verifica un reproductor MPRIS disponible. Para reproducir la experiencia de referencia con mi cuenta Spotify Premium, comprueba la versión vigente de Swiftify en https://github.com/swiftify-org/swiftify y la disponibilidad de Spotify Soloist en https://developer.spotify.com/personal/documentation/soloist. Pídeme consentimiento para el motor oficial sin interfaz y completemos la autorización en Spotify con mi propia cuenta. Elige un único motor, prueba audio real en PipeWire, progreso MPRIS, controles y Spotify Connect si está disponible. Valida la portada, el ocultamiento al pausar y las letras sincronizadas si hay coincidencia. Para el espectro comprueba CAVA y pw-record y revisa la ruta que espera services/niebla-media.py. Activa la consulta externa de letras solo a petición. Si la cuenta o el servicio no lo permiten, deja la integración MPRIS operativa con el reproductor existente y registra el estado real.

5. ACCESO, BLOQUEO Y ARRANQUE OPCIONAL

Verifica primero el bloqueo de pantalla y el fondo. Para reproducir Plymouth y la pantalla de acceso, confirma el gestor disponible, el espacio libre, el kernel en uso y el kernel previsto para el próximo arranque. Sigue docs/arranque.md. Prepara los archivos sin privilegios con ./boot/preparar.sh en un directorio privado y comprueba la vista previa. La aplicación del tema necesita mi autorización. Usa el procedimiento de Plasma Login Manager solo si efectivamente es mi gestor. Si uso otro gestor, conserva el acceso nativo y registra esa diferencia.

Tras el respaldo comprueba con lsinitrd que la imagen candidata del kernel correcto incluye el tema y sus recursos. Verifica la ruta de reversión. Pide confirmación antes de reiniciar y espera a que guarde mi trabajo. Si autorizo el reinicio, vuelve a conectar, confirma kernel y diario y comprueba que Plasma, Wayland y el acceso funcionan. Señala por separado si has observado la animación de Plymouth. Regenerar o inspeccionar el initramfs por sí solo acredita que contiene sus archivos.

6. ACEPTACIÓN Y ENTREGA

Haz la revisión final en mi sesión real. Captura el escritorio visible y una ventana maximizada, el centro con métricas, el pronóstico local si está habilitado, la isla con una tarea, Spotlight, una nueva pestaña de Firefox y el widget musical si ya reproduce. Revisa encuadre, contraste, espacios, resolución y botones accesibles. Evita datos privados en las capturas. Comprueba el día y la noche, verifica que el sol desaparece de noche y observa el movimiento y la pausa. Devuelve el fondo al horario elegido después de las pruebas. Valida las herramientas desde el proyecto de prueba. Comprueba el manifiesto y la disponibilidad de los archivos de recuperación. Si pruebas una restauración, hazlo con datos de muestra. Toma una medición corta de CPU, GPU y memoria cuando sean observables e indica qué procesos mediste. Restaura los estados que hayas cambiado solo para probar.

Deja un registro local breve con versión, cambios aplicados y cómo revertirlos por módulo. Distingue lo verificado en el equipo, lo instalado pendiente de prueba y los bloqueos concretos. Entrega una sesión utilizable y un resumen de las acciones que requieran mi intervención. Completa todo lo autorizado que puedas verificar en esta intervención.
```

## Instalar y recuperar

Ejecuta desde una sesión Plasma/Wayland. El instalador comprueba las dependencias en vez de instalar paquetes del sistema. Usa Python, PySide6, PyGObject, D-Bus, KConfig 6, KRunner, KSystemStats, el módulo QML de `libksysguard` y PipeWire con `wpctl` y `pactl`. El módulo de compilación de proyectos utiliza las herramientas ya instaladas. El widget musical se conecta por MPRIS al reproductor que inicie el usuario.

```bash
./install.py check
./install.py install
./install.py install --layout --apply-appearance
```

`--layout` integra el reloj con la isla, el centro de control, Clima · Niebla, Proyectos · Niebla y el realce de los iconos en los paneles de Plasma. Crea los paneles que faltan. `--empty-desktop` es una opción adicional de `--layout`. Apunta la vista de carpeta a un directorio vacío y conserva el contenido de Escritorio en su ubicación. Registra una carpeta con `--project-root /ruta/local` para que Spotlight pueda localizarla. La ruta se guarda fuera del repositorio.

`--apply-appearance` selecciona el estilo de Plasma, la paleta, la decoración Aurorae de Niebla y el fondo nocturno de la pantalla de bloqueo. Si el equipo ya tiene paneles personalizados, elige voluntariamente esta opción cuando quieras seleccionar esos estilos. Reabre Plasma o vuelve a iniciar sesión si el estilo anterior continúa en caché.

## Usar

- **Niebla · Horas** incluye bandadas pequeñas durante el día y estrellas fugaces de noche. Puedes activar o desactivar los detalles del cielo desde la configuración del fondo. Usan el reloj de animación existente y su pausa por batería y ventanas maximizadas.
- El **centro de control** muestra CPU, memoria física usada y total, uso de GPU y la temperatura máxima de los núcleos de la CPU. Las lecturas provienen de [KSystemStats](https://github.com/KDE/ksystemstats) y se suscriben al abrir el centro. Los sensores dependen del hardware y los controladores. Una lectura que KDE no puede proporcionar aparece como «Sin lectura».
- **Meta + Espacio** abre Spotlight si la combinación está libre. Conserva los atajos nativos de KRunner. Ejemplos de consulta son `proyecto nombre`, `repo nombre`, `perfil concentración`, `portapapeles` y `niebla settings`. KRunner mantiene sus proveedores de aplicaciones, archivos, cálculos, conversiones y comandos.
- En **Niebla Settings**, los controles simples modifican el ajuste y los ajustes complejos abren el panel nativo de KDE. El perfil se puede editar y aplicar allí. El centro de control y Spotlight también lo aplican.
- El **portapapeles visual** guarda el contenido que eliges con **Guardar selección** o **Ctrl + Mayús + V** dentro de la ventana. Por defecto el historial vive en el directorio privado de la sesión. Activa la persistencia desde sus preferencias si quieres conservarlo al cerrar sesión. Se excluyen los formatos sensibles señalados por el origen y los patrones de credenciales conocidos. Una contraseña sin marca ni patrón distintivo puede parecer texto normal. Usa la captura explícita para conservar material que hayas revisado.
- El **mosaico** se activa con **Meta + Alt + T**. **Meta + Alt + F** libera la ventana activa. **Meta + Alt + R** recalcula la disposición. Cambiar de perfil puede activar o desactivar el mosaico de acuerdo con el perfil.
- El **reloj** abre el calendario. La cápsula de **música** muestra la canción del reproductor MPRIS. Puedes pausar, reanudar o saltar a la siguiente desde el panel superior. Pulsa la canción para ver la portada, el artista y el botón para volver a la pista anterior.
- La cápsula de **actividad** muestra los turnos activos de Codex y los comandos lanzados con `niebla-run`, junto con las descargas y los temporizadores. Pasa el cursor sobre la cápsula para ver el detalle y púlsala para abrir la lista. Codex se detecta mediante los registros locales de sesión de `~/.codex/sessions` o `$CODEX_HOME/sessions` si el servicio tiene esa variable. La Isla muestra el nombre del proyecto y el último comentario de avance del chat mientras el turno está activo. En un perfil con la Isla desactivada, el reloj y el calendario siguen disponibles.
- El **widget musical** se crea en la esquina superior derecha. Muestra portada, progreso, controles y espectro CAVA durante la reproducción. El instalador incluye el lanzador Espectro · Niebla y el perfil Crepúsculo de Konsole. Swiftify puede reproducir localmente con Soloist después de vincular la cuenta mediante Spotify Connect. [Guía de configuración](docs/install.md#music-and-spotify-connect).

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

Niebla Boot integra un selector de Fedora y Windows 11 con inicio automático de Fedora en 10 segundos. GRUB, Plymouth y Plasma Login Manager se preparan de forma separada. Consulta [arranque y recuperación](docs/arranque.md). El instalador de usuario no aplica cambios privilegiados.

## Pruebas y medición

```bash
python3 -m unittest discover -s tests -v
./tools/measure.py 6 sesion_habitual
```

El informe de medición muestra CPU como porcentaje de un núcleo, memoria proporcional y tiempo de render DRM cuando el kernel expone el contador al usuario. Una celda vacía indica que el contador no estaba disponible. El valor de GPU pertenece al proceso medido.

## Proyecto

Niebla se distribuye bajo la [licencia MIT](LICENSE). Consulta el [registro de cambios](CHANGELOG.md) y la [procedencia de recursos](docs/licencias.md). El repositorio público contiene el código, la documentación y los recursos necesarios para reinstalar Niebla. Las copias de máquinas, los perfiles personales, los tokens y los historiales se guardan fuera de Git.

### Atmósfera y actividad

La fase nocturna retira el disco solar de la fotografía, añade estrellas fijas y dibuja una fase lunar aproximada, calculada localmente. La ciudad gana puntos de luz durante el atardecer y la noche. La niebla de amanecer, los vuelos ocasionales y la lluvia usan el mismo reloj del fondo. La opción **Atmósfera** permite elegir una vista previa seca, lluviosa o con niebla. La luna está colocada para encajar en el paisaje. Su posición en la imagen es artística. Las cápsulas toman matices de la fase actual y el gestor nativo conserva sus controles. El efecto de cursor del dock utiliza la estructura de tareas de Plasma 6.8 y se omite si la versión instalada no la expone. [Fases lunares de la NASA](https://science.nasa.gov/moon/moon-phases/)

El pronóstico real es opcional. Usa el nombre y las coordenadas públicas de tu propia ciudad en `$XDG_CONFIG_HOME/niebla/weather.json` (por defecto, `~/.config/niebla/weather.json`). Este bloque muestra el formato con valores de ejemplo.

```json
{"enabled": true, "city": "Mi ciudad", "latitude": -35.4, "longitude": -71.7}
```

Usa las mismas coordenadas en la configuración de Niebla · Horas para el horario solar. El fondo y el indicador del panel comparten el pronóstico y consultan cada 30 minutos durante el uso. Se envían coordenadas redondeadas a una décima de grado. Con `"enabled": false` se desactiva la consulta. Si el servicio deja de responder, el fondo conserva el ciclo de luz y las vistas previas. [Buscar una ciudad](https://open-meteo.com/en/docs/geocoding-api) · [Pronóstico de Open‑Meteo](https://open-meteo.com/en/docs)

El widget **Proyectos · Niebla** abre el lanzador, muestra ramas Git y reconoce los puertos que abren los procesos seguidos por Niebla. La isla del reloj muestra un proceso en curso al iniciarlo con `niebla-run`. Una compilación que mida sus etapas puede enviar porcentajes reales dentro del proceso con `niebla-run --report 45`. Las tareas que carecen de porcentaje se muestran con progreso indeterminado.
