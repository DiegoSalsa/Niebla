# Install Niebla with an agent

[Manual installation](install.md) · [Prompt completo en español](../README.es.md#instala-niebla-con-tu-agente)

Copy this prompt into an agent with terminal access and access to your live Plasma session.

```text
Install Niebla and verify it in my live graphical session. Work in stages. Keep a record of the versions, changes and recovery steps. Continue with all independent steps if something is blocked.

Use https://github.com/DiegoSalsa/Niebla as the canonical source. Read the README, installer, boot instructions and asset licenses. Use the latest compatible stable tag, at least v1.4.0, and record its commit SHA. Use a clean checkout outside my projects. Fedora 45 KDE with Plasma 6.8 and Wayland is the reference. Verify my actual distro, session, Qt, Plasma, KWin, GPU, display scaling, audio and login manager. Check the required packages before installing. For any other distro, validate components individually and explain unfinished checks.

Inventory the current desktop, services and package versions. Use the original desktop as the baseline. Make a private dated snapshot with ./install.py backup, and save separate copies of any editor, browser, terminal and file-manager settings you modify. Record the snapshot and verify the files are readable. Preserve existing files, user accounts, browser profiles, editor extensions and credentials. Leave Windows storage, disk layout, EFI, GRUB, Secure Boot, encryption, SELinux, firewall and security updates alone. Ask before privileged or destructive actions, restarting, or logging me out. Keep all credentials, MFA codes and OAuth tokens in the provider or keyring UI.

Run ./install.py check, then ./install.py install --layout --apply-appearance as my normal desktop user. Reuse functioning components on an upgrade. Only use --empty-desktop when I want an empty view. It keeps my Desktop files in place. Register a project path only if I select an existing folder. Verify the floating dock, applications from all virtual desktops, window controls, edge snapping, double-click in Dolphin, useful shortcuts, Plasma gestures and the optional tiling script. Keep the Magic Lamp minimize effect and keep the 3D cube off.

Use my city or coordinates for the solar wallpaper. Ask which city if the location is unknown or ambiguous. Set the same coordinates in the wallpaper and the optional weather configuration described in the manual. Explain that Open-Meteo receives approximate coordinates and let me choose whether to enable it. Check day, night, sunrise and sunset with the same landscape. Verify birds, shooting stars, and the animation pause on battery and behind maximized windows. Return the wallpaper to its normal solar schedule after testing.

Check the control center sensors for CPU, RAM, GPU and temperature. Verify the controls for audio, brightness, connectivity, focus mode, timers and battery profiles without leaving test settings enabled. Check the clock, calendar, activity island, Spotlight, the projects widget, settings and visual clipboard with sample data. Display unavailable readings honestly and verify that widgets use normal Plasma entry points.

Preserve my editor, terminal setup, accounts and existing project toolchains. Check Git, GitHub CLI, supported Node.js LTS, pnpm, PostgreSQL client, and Docker with Compose, reusing what already works. Use official upstream sources and ask before installing system packages. Keep Docker rootless if practical. Next.js, React, TypeScript, Prisma, Vercel and Supabase belong in the relevant projects or official CLI tools. Verify in a disposable sample project. Check the optional Firefox profile style before applying it to my existing profile.

Use my current MPRIS music player when possible. Verify playback, cover art, controls and automatic hiding. With my approval, set up a single native Spotify-compatible player if needed. Swiftify can use Soloist when my account and provider configuration support it. Ask separately for that engine and OAuth. If provider access blocks playback, document the exact blocker and leave the rest of the desktop functional.

Only prepare Plymouth and the login manager after explicit administrator approval. Follow the repo's Fedora boot guide, confirm the active boot tools, and verify the backups and recovery commands first. Coordinate any reboot with me so I can save my work. Confirm the desktop and lock screen still work after changes.

Finish with actual checks in my main session. Take private, reviewed screenshots of the desktop and core components. Record what was verified and any limitation found. Restore test states and leave clear commands to undo changes by component.
```
