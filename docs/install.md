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
./install.py setup
```

Choose `y` to install the widgets and apply the panel layout, palette, window decoration, and lock-screen theme. Existing panels can be reused. Save any open work and sign out and back in if Plasma still shows cached styles. A tagged version can be installed with its [release instructions](https://github.com/DiegoSalsa/Niebla/releases). The guided `setup` command is available on the main branch.

Use `./install.py install` to register the components without applying the Niebla layout or appearance. To configure those separately, add `--layout` or `--apply-appearance`. Add `--empty-desktop` with the layout if you want a clean desktop view while keeping the files in your Desktop directory. Pass `--project-root "$HOME/Projects"` with either installation command to register an existing project directory.

The desktop setup runs as your user. Firefox styling and Fedora boot themes are optional separate steps. The music widget uses the player you already run through MPRIS. The project tools use Git, your editor and any development runtimes you already have configured.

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

For Firefox styles, use `./firefox/profile.py install` and restart Firefox normally. To revert them, close Firefox and run `./firefox/profile.py uninstall`. Follow the [Fedora boot and recovery guide](arranque.md) if you choose to install Plymouth and Plasma Login Manager artwork.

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
