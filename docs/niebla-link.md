# Niebla Link · fase 1

Niebla Link conecta equipos con Fedora KDE Plasma 45 y Wayland en una misma LAN IPv4. El módulo queda desactivado tras una instalación nueva y se controla desde **Niebla Settings → Niebla Link**. La tarjeta del Centro de control muestra su estado y abre esa sección.

## Instalar y conectar

1. Instala Niebla con `./install.py install` en cada equipo. Link usa el servicio Avahi, sus herramientas de consola, OpenSSL e iproute. En Fedora los paquetes son `avahi`, `avahi-tools`, `openssl` e `iproute`. La instalación de Niebla es por usuario.
2. Conecta los equipos a la misma LAN y activa Link en ambos. Si la red filtra tráfico, permite mDNS (UDP 5353) y TCP 42771–42772 en la zona de esa LAN. Las redes de invitados con aislamiento entre clientes impiden la conexión.
3. Selecciona el otro equipo y pulsa **Emparejar**. Escribe el código completo que muestra Niebla Link en el otro equipo y repite el procedimiento en sentido inverso. Comprueba los códigos directamente en las dos pantallas o por otro canal de confianza. El nombre que anuncia un equipo sirve para localizarlo.
4. Habilita en el equipo receptor las capacidades que quieras conceder a ese dispositivo. Emparejar no concede permisos. Puedes revocar cada permiso o pulsar **Olvidar equipo** para retirar todos sus accesos.

El instalador registra un servicio de usuario de systemd ligado a la sesión gráfica. La habilitación se conserva al iniciar sesión. Al apagar el módulo se cierran las escuchas y se retira el anuncio. Las identidades emparejadas se conservan para la siguiente activación.

Link complementa Avahi con consultas mDNS IPv4 desde puertos efímeros para recibir respuestas unicast si la red pierde las respuestas multicast. Los equipos descubiertos por este mecanismo siguen el mismo procedimiento de emparejamiento y verificación del certificado.

## Capacidades

- **Portapapeles.** Pulsa **Enviar portapapeles** con el texto ya copiado y revísalo en el diálogo. El otro equipo puede pulsar **Copiar texto recibido** durante cinco minutos. El envío funciona en ambos sentidos y admite texto UTF-8 de hasta 64 KiB. Los textos marcados como sensibles y los patrones de credenciales conocidos quedan excluidos. Cada envío requiere confirmación porque un filtro de texto no puede reconocer todos los secretos.
- **Archivos.** **Enviar archivo** abre el selector local. El receptor debe haber concedido el permiso de archivos. Los archivos completados aparecen en **Archivos recibidos**, dentro de `${XDG_STATE_HOME:-$HOME/.local/state}/niebla/link/inbox`. Se conservan los dos originales cuando un nombre coincide. El límite es de 512 MiB por archivo y 2 GiB o 128 archivos en la bandeja. Los archivos se guardan con permisos privados. Los envíos parciales se descartan y se pueden reintentar desde el selector. Se excluyen rutas de configuración y credenciales habituales, nombres de claves y contenido con patrones de credenciales reconocibles. Comparte únicamente archivos cuyo contenido hayas revisado.
- **Monitorización.** Selecciona un equipo emparejado para consultar CPU, RAM y GPU. Cada lectura necesita permiso del equipo consultado. La vista lee KSystemStats mientras el equipo está seleccionado. Los sensores ausentes o vencidos se muestran como **Sin lectura**.
- **Sincronización de Niebla.** Concede el permiso de ajustes y selecciona las categorías que quieras compartir en ambos equipos. Puedes sincronizarlas manualmente o activar la sincronización automática. La primera diferencia y los cambios concurrentes se presentan para resolverlos con una elección explícita. Se comparten los perfiles, el perfil activo, el fondo y las animaciones, los módulos y el clima seleccionados, usando los ajustes nativos de Niebla. La selección del perfil activo aplica sus opciones. Las rutas locales, la memoria privada y las identidades de Link permanecen fuera de la sincronización.
- **Terminal remota.** Autoriza la capacidad de terminal en el equipo receptor y pulsa **Abrir terminal remota**. Konsole abre una sesión interactiva con el shell del usuario remoto sobre el TLS autenticado de Link, con entrada, salida, señales de teclado y cambios de tamaño. El permiso permite ejecutar comandos como ese usuario y puede revocarse de inmediato. Las sesiones también se cierran al apagar Link, olvidar el equipo o perder el cliente durante treinta segundos.

## Integración y decisiones

| Tecnología | Evaluación |
| --- | --- |
| KDE Connect | Resuelve detección, emparejamiento, portapapeles y archivos con una identidad y plugins por dispositivo. Su D-Bus permite controlar un emparejamiento existente. Link necesita un ciclo de vida y permisos propios, aplicar el filtro de portapapeles de Niebla y añadir telemetría entre escritorios Linux. Ajustar los plugins de KDE Connect afectaría el uso independiente de ese emparejamiento. [Arquitectura upstream](https://github.com/KDE/kdeconnect-kde) |
| Avahi y OpenSSL | Avahi anuncia y resuelve `_niebla-link._tcp` por DNS-SD. Niebla Link usa HTTP sobre TLS 1.3 con autenticación mutua. La primera escucha presenta únicamente un certificado público. La segunda requiere certificados aprobados y comprueba su huella completa. El código de emparejamiento representa la huella SHA-256 del certificado. [Avahi](https://avahi.org/), [TLS en Python](https://docs.python.org/3/library/ssl.html) |
| Plasma y Wayland | Qt Quick y Qt ofrecen acceso al portapapeles desde la ventana activa. KSystemStats alimenta la vista remota con los mismos sensores base del Centro de control. Para una pantalla extendida, KWin dispone de salidas virtuales de captura y Plasma ofrece los portales correspondientes. Una fase posterior debe validar una salida independiente que el compositor pueda colocar junto al monitor principal y el transporte hacia el notebook. [KSystemStats](https://github.com/KDE/ksystemstats), [salidas virtuales en KWin](https://kde.org/announcements/changelogs/plasma/5/5.23.5-5.24.0/), [integración con el portal](https://kde.org/announcements/changelogs/plasma/6/6.4.5-6.4.90/) |
| Konsole y PTY | La terminal de Continuidad usa Konsole en el cliente y una pseudoterminal Linux en el equipo remoto. La autenticación y el permiso independiente se conservan en Link; no se necesita un servicio SSH. |
| Deskflow | Candidato para compartir teclado y ratón. En Wayland usa libei y libportal. La fase correspondiente debe verificar captura y control con los portales de KDE. [Compatibilidad de Deskflow](https://github.com/deskflow/deskflow/wiki/Project-FAQ) |
| PipeWire | Candidato para transportar audio con los módulos RTP y mezclarlo con el audio local en la salida seleccionada. La fase correspondiente debe definir cómo autorizar el flujo, y validar latencia, reloj y reconexión. [RTP de PipeWire](https://pipewire.pages.freedesktop.org/pipewire/devel/page_rtp_module_internals.html), [mezcla y enrutamiento](https://pipewire.pages.freedesktop.org/pipewire/devel/page_overview.html) |

El certificado y la clave privada se generan en cada equipo. Las identidades aprobadas y sus permisos quedan bajo `niebla/link` en el directorio de estado del usuario, fuera de las copias de configuración que hace el instalador. Avahi publica la huella y el nombre mDNS del equipo. Los datos de las capacidades circulan directamente por TLS en la LAN. Cada solicitud vuelve a comprobar el permiso y las transferencias comprueban revocaciones antes de guardar el archivo definitivo.

## Verificar en dos equipos

1. Con Link apagado, comprueba que `systemctl --user is-active niebla-link.service` devuelve `inactive`. Actívalo en ambos equipos y comprueba que aparecen automáticamente. Introduce primero un código incorrecto y después confirma el que muestra cada pantalla.
2. Envía texto en ambas direcciones. Prueba una selección marcada como sensible, un texto de prueba con estructura de credencial y un archivo público cuya suma SHA-256 puedas comparar en ambos extremos. Revoca cada permiso y repite la operación correspondiente.
3. Autoriza las métricas y compáralas con el monitor de sistema de Plasma del equipo remoto. Si una GPU carece de sensor, verifica **Sin lectura**. Desconecta y reconecta un equipo. La vista debe dejar de mostrar las lecturas anteriores y volver a recibirlas con el emparejamiento existente.
4. Para medir el proceso de Link, ejecuta `./tools/measure.py 30 link-inactivo` con Link activo y la vista cerrada. Repite como `link-monitorizando` con el equipo seleccionado. El informe da PSS en MiB y CPU en porcentaje de un núcleo. D-Bus, KSystemStats y Avahi son servicios compartidos.

Las pruebas automatizadas se ejecutan con `/usr/bin/python3 -m unittest discover -s tests -v`.
