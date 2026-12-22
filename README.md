# Niebla

[Español](README.es.md) · [Gallery](docs/gallery.md) · [60-second demo](docs/gallery.md#60-second-demo) · [Benchmarks](docs/benchmarks.md) · [Releases](https://github.com/DiegoSalsa/Niebla/releases)

A modular KDE Plasma desktop for Fedora. Niebla brings together floating panels, a compact dock, a solar wallpaper, a system dashboard, a music widget, and tools for managing development projects. It runs in Plasma on Wayland using Qt Quick and KDE services.

![Niebla on a real Fedora desktop. Birds cross the sky during the day and a shooting star passes beneath the moon at night.](docs/media/niebla-dia-y-noche.gif)

The wallpaper keeps the same skyline as the light changes. It can follow sunrise and sunset in your city and pause its animation on battery or behind a maximized window.

## Install manually

Open Konsole from a Plasma Wayland session. The guided setup checks your system, asks before applying the desktop layout and appearance, then creates a private recovery snapshot. Run it as your regular desktop user.

```bash
git clone --depth 1 https://github.com/DiegoSalsa/Niebla.git
cd Niebla
./install.py setup --empty-desktop
```

- If the compatibility check reports missing dependencies, see the [Fedora package list](docs/install.md#fedora-dependencies).
- The `--empty-desktop` option reproduces the clean desktop and keeps the Desktop directory intact. Omit it to keep the folder view visible.
- To match the local sunrise, sunset, and weather to your own city, see [City and weather](docs/install.md#city-and-weather).
- For a component-only install, optional Firefox styling, and recovery instructions, see the [manual installation guide](docs/install.md).
- For the guided setup with an agent, use the [English prompt](docs/agent-setup.md) or the [Spanish prompt](README.es.md#instala-niebla-con-tu-agente).

## Explore Niebla

| Component | What you can do |
| --- | --- |
| **Hours and Weather** | Set a local solar schedule, preview weather effects, and see the forecast in the panel. |
| **Control Center** | Adjust audio, brightness, connectivity, power and focus modes. Read CPU, RAM, GPU and CPU temperature from KSystemStats when sensors are available. |
| **Activity Island and music** | See active Codex turns, project commands, downloads and timers beside the clock. Control MPRIS playback from the top panel or the album-art widget, with a live spectrum when CAVA is installed. [Swiftify and Soloist setup](docs/install.md#music-and-spotify-connect) |
| **Spotlight, Projects and Clipboard** | Search with KRunner, launch project workspaces, follow local processes and ports, and save selected clipboard entries. |
| **Niebla Link 1.2** | Pair Linux computers on the same local network, share clipboard text and files, view hardware metrics, synchronize Niebla settings, use a remote terminal in Konsole, continue projects, and wake compatible devices. Share the keyboard, pointer and audio across paired devices with per-device permissions. [Setup guide in Spanish](docs/niebla-link.md) |
| **Window management** | Use the floating dock, optional tiling, and a touchpad gesture for Show Desktop. |
| **Appearance and boot** | Apply the Plasma palette, Aurorae decoration and lock screen. Niebla Boot adds a graphical Fedora/Windows selector, and Plymouth and login themes have a [separate setup and recovery guide in Spanish](docs/arranque.md). |

See the [visual gallery](docs/gallery.md) for screenshots, demo chapters, and component notes. Some UI labels in the current release are in Spanish.

## Compatibility

The desktop installer requires **Plasma 6.8 or later on Wayland**. Test status applies to Niebla. Package versions are from the linked distributions and can change.

| Distribution | Plasma in the referenced release | Niebla status |
| --- | --- | --- |
| [Fedora KDE Plasma Desktop 45](https://fedoraproject.org/kde/download/) | 6.8.4 on the test machine | Verified on a Samsung Galaxy Book4, including the active desktop and Fedora-specific boot components. |
| [Fedora Kinoite 45](https://fedoraproject.org/kinoite/) | Fedora KDE Plasma stack | Untested. Dependency installation and the system boot procedure need separate validation on the Atomic edition. |
| [Arch Linux](https://archlinux.org/packages/extra/x86_64/plasma-desktop/) | 6.8.4 in the checked package | Meets the Plasma version requirement. Desktop installation and distro-specific dependencies remain untested. |
| [Kubuntu 26.10](https://kubuntu.org/news/kubuntu-26-10-release-notes/) | 6.7.5 | Below the minimum with the release packages. |
| [Kubuntu 26.04 LTS](https://www.kubuntu.org/news/kubuntu-26-04-release-notes/) | 6.6 LTS | Below the minimum with the release packages. |
| [Debian 13](https://www.debian.org/releases/trixie/release-notes/whats-new.html) | 6.3.6 | Below the minimum with the release packages. |

## Benchmarks and recovery

The [benchmark report](docs/benchmarks.md) includes raw CPU and PSS RAM samples from the Galaxy Book4, a real battery-discharge test, and instructions to reproduce the measurements. Each result describes its workload and measurement window.

The setup prints a recovery snapshot ID. From the checkout, run `./install.py restore SNAPSHOT_ID` to restore it, or `./install.py uninstall` to restore the original installation snapshot. The [manual guide](docs/install.md#recovery) covers where those snapshots live.

Niebla is available under the [MIT license](LICENSE). See the [changelog](CHANGELOG.md) and [asset provenance](docs/licencias.md).
