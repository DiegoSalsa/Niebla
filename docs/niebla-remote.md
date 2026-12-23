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
