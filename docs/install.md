# Manual installation

[English README](../README.md) · [Español](../README.es.md#instalación-manual-rápida)

Run these steps from Konsole while logged in to **KDE Plasma 6.8 or later on Wayland**. The reference system is Fedora KDE Plasma Desktop 45. See the [compatibility table](../README.md#compatibility) for other distributions.

## Fedora dependencies

Fedora KDE ships many of the dependencies. If `./install.py check` reports missing commands or Python modules, install the Fedora packages as needed.

```bash
sudo dnf install git python3 python3-gobject python3-pyside6 plasma-workspace \
  kf6-kpackage kf6-kconfig kf6-kcmutils qt6-qtbase ksystemstats libksysguard \
  wireplumber pulseaudio-utils
```

## Guided setup

```bash
git clone --depth 1 https://github.com/DiegoSalsa/Niebla.git
cd Niebla
./install.py setup --empty-desktop
```

Choose `y` to install the widgets and apply the panel layout, palette, window decoration, and lock-screen theme. The music widget is initially placed in the upper-right of the desktop. Existing panels and music widget locations are reused. Save any open work and sign out and back in if Plasma still shows cached styles. A tagged version can be installed with its [release instructions](https://github.com/DiegoSalsa/Niebla/releases).

Use `./install.py install` to register the components without applying the Niebla layout or appearance. To configure those separately, add `--layout` or `--apply-appearance`. Add `--empty-desktop` with the layout if you want a clean desktop view while keeping the files in your Desktop directory. Pass `--project-root "$HOME/Projects"` with either installation command to register an existing project directory.

The Niebla appearance includes lavender folder icons and the Ciruela palette. Window controls are supplied by Aurorae for KWin windows, by Breeze for GTK 3, and by the Niebla stylesheet for standard GTK 4 headers. Applications with their own title bars need application-specific support.

The desktop setup runs as your user. Firefox styling and Fedora boot themes are optional separate steps. The music widget uses the player you already run through MPRIS. The project tools use Git, your editor and any development runtimes you already have configured.

## Music and Spotify Connect

For the live spectrum, install CAVA and the PipeWire command-line tools if they are missing. Fedora provides them as `cava` and `pipewire-utils`. Niebla detects CAVA on the session's `PATH` or under `~/.local/bin/`. The optional **Espectro · Niebla** application entry opens CAVA in Konsole with the included Crepúsculo profile. That profile uses JetBrainsMono Nerd Font Mono when it is installed.

Any MPRIS player can supply the music widget. For a Spotify Premium account, the reference setup uses Swiftify and the official Soloist playback engine. The tested versions are Swiftify 0.26.0 and Soloist 2.1.1.4. Check the upstream releases for builds compatible with your system.

1. Install Swiftify using its [upstream instructions](https://github.com/swiftify-org/swiftify). Configure your personal Spotify developer client ID and complete the app's sign-in flow when requested.
2. When using Soloist, obtain the binary and your personal API key from [Spotify for Developers](https://developer.spotify.com/personal/documentation/soloist). Place the binary on the session's `PATH` and configure the key using the [Swiftify Soloist guide](https://github.com/swiftify-org/swiftify#spotify-soloist). Keep the key private and the key file readable only by your user.
3. Open Swiftify and start playback once to launch Soloist. Open Spotify on a phone or computer on the same network, then select **Swiftify** in the Spotify Connect device picker. If the device is missing, use the Spotify desktop app on the same computer as Swiftify. On Fedora, the Spotify client is also available through [Flathub](https://flathub.org/apps/com.spotify.Client).
4. Return to Swiftify, select a song and check that the player volume is above zero. Playback continues through Soloist after closing the Spotify desktop app. Soloist stores its paired session on the local computer and restores it on later launches. [Spotify Connect authentication](https://developer.spotify.com/personal/documentation/soloist/concepts/authentication).
5. Check that playback advances in Swiftify and the Niebla widget displays the title, cover, progress and live spectrum. Pause to verify that the widget hides. In the expanded widget, lyrics can be requested explicitly when a matching synchronized lyric is available.

With Swiftify running, the local Soloist status can be checked with `soloist ctl status -D "${XDG_DATA_HOME:-$HOME/.local/share}/Swiftify/soloist"`. A paired active device reports `logged in: yes` and `active device: yes`. The Spotify account, downloaded binaries, API keys, sessions and caches are managed locally by their respective applications. Update Soloist from its official download page when its build expires.

## Resume in Codex

Select a project in **Proyectos · Niebla**, then choose **Retomar en Codex**.
With Puro Accounts installed and its shared local history enabled, select
an account and, when prompted, a chat. The project path and its Git worktrees
determine which chats are listed. The most recently updated conversations
appear first, including archived chats. Puro Accounts opens the selected
local thread in ChatGPT Desktop.

## City and weather

1. Find the public latitude and longitude of your city using a map or [Open-Meteo's city lookup](https://open-meteo.com/en/docs/geocoding-api).
2. Right-click an empty area of the desktop, open **Configure Desktop and Wallpaper**, and select **Niebla · Horas**. Select the solar schedule and enter those coordinates for sunrise and sunset.
3. To enable local forecasts, create `$XDG_CONFIG_HOME/niebla/weather.json` (usually `~/.config/niebla/weather.json`) using the same coordinates and your city's name. The values below are examples.

```json
{"enabled": true, "city": "My city", "latitude": -35.4, "longitude": -71.7}
```

Forecasts are requested from [Open-Meteo](https://open-meteo.com/en/docs) with coordinates rounded to one decimal place. Set `enabled` to `false` to turn weather requests off. The solar wallpaper will continue using its locally configured coordinates.

## Recovery

```bash
./install.py backup
./install.py restore SNAPSHOT_ID
./install.py uninstall
```

Backups live under `${XDG_STATE_HOME:-$HOME/.local/state}/niebla/backups`. `restore` saves the current state before restoring the selected snapshot and reloads Plasma. `uninstall` restores the initial managed configuration. If you moved the source checkout, the installed recovery script is under `${XDG_DATA_HOME:-$HOME/.local/share}/niebla-suite/install.py`.

For Firefox styles and the Niebla window controls in the tab bar, use `./firefox/profile.py install` and restart Firefox normally. To revert them, close Firefox and run `./firefox/profile.py uninstall`.

Follow the [Fedora boot and recovery guide](arranque.md) to set up Niebla Boot for GRUB, Plymouth or Plasma Login Manager.

## Niebla Memory

Run `./install.py memory` to create a private Markdown file under
`${XDG_CONFIG_HOME:-$HOME/.config}/niebla/memory/` and link the installed
Puro Accounts profiles to it. Run it again after adding a profile.
The command preserves existing profile instructions and points them to the
shared file. Codex discovers these instructions when starting a session.

Open the shared `AGENTS.md` in Kate to consult, edit, or remove preferences
and work rules. Keep project decisions in Markdown files in the same private
folder and share only decisions intended for your collaborators in the
repository's own `AGENTS.md` or existing documentation. Other agents with
permission to read local files can be directed to the relevant file.
ChatGPT sessions need access to the file through their environment or an
explicitly provided source.

`./install.py backup` saves the memory in the private snapshot.
`./install.py restore-memory SNAPSHOT_ID` archives the current state and
recovers the memory from the selected snapshot without reloading Plasma.
Desktop restore and uninstall operate on the desktop configuration.
