# Niebla Remote · Diseño e integración

## Auditoría previa

| Componente de Link | Decisión |
|---|---|
| `niebla_link_transport.py` | Conservar identidad X.509 P-256, código SHA-256 en base32, TLS 1.3 mutuo y límites HTTP. La escucha LAN mantiene su filtro de subred. |
| `niebla_link.py` | Usar el registro de pares y sus permisos, tickets de revocación, ciclo de vida del servicio de usuario y estado D-Bus. |
| `niebla_link_discovery.py` | Conservar DNS-SD y anuncios LAN. El cliente móvil puede introducir la dirección y comprobar el código completo. |
| `niebla_link_portal.py` | Extender el cliente del portal a ScreenCast y RemoteDesktop combinados. Reutilizar gestión de consentimiento, descriptores y cierre. |
| `niebla_link_input.py` | Reutilizar validación de eventos evdev. El escritorio remoto tendrá su propia sesión de entrada y coordenadas relativas al monitor. |
| `niebla_link_audio.py` | Reutilizar consulta de la salida PipeWire mediante pactl. Remote captura una fuente monitor de la salida, sin modificar el enrutamiento de Link. |
| `ui/LinkSettings.qml` | Integrar emparejamiento móvil y estados y permisos de Remote en la sección existente. |
| `niebla_codex.py`, `niebla_codex_resume.py` | Mantener las funciones actuales de Proyectos. Para controlar conversaciones, usar el protocolo oficial de App Server. |

Referencias de las interfaces consultadas:

- [XDG RemoteDesktop](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html)
- [XDG ScreenCast](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.ScreenCast.html)
- [Codex App Server](https://developers.openai.com/codex/app-server/)

El servicio sigue ejecutándose en la sesión gráfica del usuario. Los permisos de Remote son independientes de los de escritorio compartido.

## Instalación y emparejamiento

1. Instala Niebla desde esta rama mediante el instalador habitual y activa Link en Niebla Settings. Para Remote se requieren PyGObject con Gst 1.0, `pipewiresrc`, `jpegenc`, `appsink`, `videoconvert`, `videoscale`, `videorate` y, para audio, `pulsesrc`, `audioconvert` y `audioresample`. En Fedora estos componentes se distribuyen con GStreamer, sus plugins y PipeWire.
2. Compila el cliente Android con JDK 17 y el SDK Android 35. Desde `android/remote`, ejecuta `./gradlew assembleDebug`. El APK está en `app/build/outputs/apk/debug/app-debug.apk`. Android 10 o posterior.
3. Abre **Mi identidad** en el teléfono. Comparte su certificado público con el escritorio y verifica el código completo de 52 caracteres mediante un canal de confianza. En Niebla Settings → Niebla Link → Niebla Remote, pulsa **Añadir teléfono** y registra el certificado y el código. La clave privada permanece en Android Keystore.
4. Selecciona el dispositivo y habilita las capacidades que deseas conceder. Pantalla, teclado y puntero, audio, persistencia del consentimiento, lectura de Codex, control de Codex y respuesta a autorizaciones son permisos independientes.
5. En Android selecciona un equipo descubierto o introduce su dirección IP. El puerto TLS habitual de Link es 42772. Comprueba e introduce el código del escritorio que muestra Niebla Settings. Inicia la sesión y confirma los monitores y los dispositivos en el diálogo del portal de Wayland.

La transmisión utiliza fotogramas JPEG y audio PCM estéreo de 48 kHz sobre solicitudes acotadas de TLS mutuo. Remote adapta el perfil de JPEG y resolución según los tiempos de respuesta. Los eventos de entrada se aplican en las coordenadas lógicas del monitor seleccionado. La captura de audio usa el monitor PipeWire de la salida predeterminada.

## Control desde el teléfono

- El modo **Panel táctil** mueve el cursor del escritorio de forma relativa. Desliza lentamente para apuntar con precisión, y más rápido para recorrer la pantalla. Toca una vez para el clic principal y toca con dos dedos para el clic derecho.
- Desliza dos dedos para desplazar páginas y listas. Pellizca para acercar o alejar la imagen, hasta 4×. También puedes usar los controles de zoom de la interfaz.
- Los botones **Clic**, **Derecho** y **Arrastrar** permiten actuar sobre la posición del cursor sin tocar un elemento pequeño del escritorio. Para arrastrar, apunta primero con el cursor, activa **Arrastrar**, mueve el dedo y pulsa **Soltar**.
- El modo **Directo** conserva el toque sobre la imagen para quienes prefieren seleccionar por posición. Con la imagen ampliada, desplaza dos dedos para recorrer la zona visible.
- Abre **Teclado** para escribir o usar las teclas rápidas. Puedes introducir o pegar textos de varias líneas sin límite fijo de longitud. Al enviarlos, Remote distribuye las pulsaciones en lotes según la capacidad de recepción; **Cancelar resto** detiene el texto aún pendiente de envío. Al girar el teléfono, la vista se adapta al formato horizontal.

## Conectividad

En LAN, Remote comparte la escucha HTTPS de Link. Para acceso directo por Internet, activa la escucha independiente de Remote desde Niebla Settings → Conexiones por Internet. Su puerto predeterminado es 42773. Este puerto solo admite las operaciones de Remote para certificados emparejados. Si el anfitrión dispone de una dirección alcanzable por el teléfono, introduce esa dirección y puerto. La conexión directa a través de NAT requiere que exista una ruta hacia el puerto.

### Retransmisor WebSocket

El proyecto Node.js de `relay-vercel/` se puede desplegar como Vercel Function con Fluid Compute. La configuración usa São Paulo (`gru1`) y el endpoint `/api/relay`. Necesita un dominio de producción accesible para las aplicaciones de escritorio y Android.

1. Genera un canal hexadecimal con `openssl rand -hex 32` y conserva el valor fuera de Git. Calcula SHA-256 sobre el texto hexadecimal, sin el salto de línea, y configura solo esa huella en la variable de producción `NIEBLA_RELAY_CHANNEL_HASH`.
2. En el PC, abre Niebla Settings → Niebla Link → Conexiones por Internet. Selecciona WebSocket, escribe el nombre del servidor, puerto 443 y el canal. El servicio de escritorio utiliza libsoup 3 con introspección de GObject para conectarse por WSS.
3. En el teléfono, configura el mismo servidor y canal. Si la LAN deja de estar accesible, el cliente cambia a Internet automáticamente. **Usar Internet incluso en la red local** permite verificar la ruta por Vercel desde casa. La sesión indica qué ruta está usando.

El PC inicia conexiones salientes por HTTPS y WSS. Link aplica los permisos y verifica ambos certificados dentro del túnel TLS 1.3. Vercel recibe solo los bytes cifrados. Cuando el PC y Android llegan a distintas instancias de Vercel, estas usan el Runtime Cache regional para intercambiar fragmentos numerados de cifrado, con una caducidad de 25 segundos. Las conexiones se renuevan antes del límite de duración de Vercel. Las pulsaciones o instrucciones de entrega incierta no se reenvían automáticamente.

### Retransmisor TCP autohospedado

El transporte anterior sigue disponible en una máquina con dirección pública y certificado TLS válido:

```sh
python3 services/niebla_remote_relay.py --port 4433 --certificate /ruta/certificado.pem --key /ruta/clave.pem
```

Selecciona el modo TCP e introduce el mismo servidor, puerto y canal en ambos equipos. La conexión P2P directa automática a través de NAT mediante ICE/STUN sigue pendiente. La retransmisión por Vercel permite usar redes diferentes incluso sin abrir un puerto en el router.

## Codex

La vista de Codex usa el ejecutable local `codex app-server --listen stdio://`. Permite enumerar y leer conversaciones almacenadas, reanudar una, iniciar un turno, recibir actualizaciones y diffs, y responder a peticiones de autorización de ejecución, cambios de archivos y permisos para el turno que admite el protocolo. Las operaciones de control y aprobación requieren sus respectivos permisos de Link, además de la lectura.

Remote utiliza la configuración y las políticas locales de Codex. Un App Server independiente puede reanudar sesiones almacenadas compatibles. Para conversaciones con turnos activos en otro proceso, Remote comprueba el registro local de actividad y requiere continuar desde el escritorio remoto. La afiliación a una cuenta, el proveedor, las herramientas solicitadas y el formato de almacenamiento pueden limitar la reanudación. Las autorizaciones de otros clientes de Codex y de otros perfiles de Puro Accounts requieren usar el cliente que tiene activa esa sesión; Remote no modifica sus configuraciones ni sus credenciales.

## Acceso desatendido y seguridad

- Se requiere certificado emparejado y los permisos específicos de Link en cada solicitud. El ajuste de persistencia solicita un token restaurable al portal, únicamente si el usuario lo permite. Los tokens se guardan localmente por dispositivo y tipo de sesión en el directorio privado de Link.
- Una autorización retirada elimina los tokens de Remote para ese dispositivo, cancela la sesión pertinente e invalida sus tickets. Olvidar un dispositivo elimina su certificado.
- El portal y Niebla Settings muestran la actividad de la sesión. También aparece el estado de Remote en el Centro de control. Una sesión de pantalla se cierra por desconexión, pérdida del portal, bloqueo de pantalla, suspensión o vencimiento del tiempo de espera.
- Tras reinicio solo puede existir una sesión de Remote cuando Link y la sesión gráfica del usuario estén activos, el portal autorice la captura y la pantalla esté desbloqueada. El gestor de login, la pantalla de bloqueo y el usuario root quedan fuera de este servicio.
- Las operaciones de Codex funcionan independientemente de la captura de escritorio. La conexión del cliente se cancela al perder el primer plano y el servicio local de Codex se cierra tras expirar la sesión Remote.

## Validación

Durante el desarrollo se ejecutaron las pruebas existentes de Niebla, nuevas pruebas de emparejamiento, permisos separados y revocación, aislamiento de la escucha directa y retransmisión TLS mutua con dos certificados. También se compiló el APK y se verificó su firma de depuración.

En el host de referencia se confirmaron RemoteDesktop v2, ScreenCast v6 y los plugins GStreamer. Con Codex CLI 0.178.0 se enumeraron 13 sesiones existentes, se consultó el historial de una sesión guardada y se reanudó mediante App Server, sin iniciar un turno. La captura real autorizada por Wayland en el monitor de 1920×1080 produjo 50 fotogramas JPEG (6.278.285 bytes) durante cinco segundos, con el perfil intermedio. La integración completa con el cliente Android se prueba en el dispositivo físico antes de aprobar la rama.

La prueba de codificación sintética de 30 fotogramas JPEG 16:9 de GStreamer dio 0,039 s a 640×360, 0,078 s a 960×540 y 0,215 s a 1600×900 en este equipo. Este ensayo mide codificación local y no el rendimiento de extremo a extremo.

Pruebas de aceptación pendientes de validar en hardware: selección de varios monitores, entrada y audio reales, latencia y consumo con movimiento, pérdida de red, acceso remoto con token restaurado, bloqueo/suspensión/reinicio y retransmisión a través de dos redes públicas independientes.
