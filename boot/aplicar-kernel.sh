#!/usr/bin/bash
set -euo pipefail
umask 077
[[ $EUID == 0 && $1 =~ ^[A-Za-z0-9._+-]+$ && $(uname -r) == "$1" ]]
kernel=$1
target="/boot/initramfs-$kernel.img"
[[ -f $target && ! -L $target ]]
[[ $(plymouth-set-default-theme) == niebla ]]
test -s /usr/share/plymouth/themes/niebla/niebla.plymouth
install -d -m 0700 /var/backups/niebla
backup=$(mktemp -d "/var/backups/niebla/initramfs.$kernel.XXXXXXXX")
cp -a -- "$target" "$backup/initramfs.img"
printf '%s\n' "$kernel" > "$backup/kernel"
candidate=$(mktemp "/boot/.niebla-$kernel.XXXXXXXX.img")
trap 'rm -f -- "$candidate"' EXIT
dracut --force "$candidate" "$kernel"
lsinitrd "$candidate" > "$backup/contenido-nuevo.txt"
grep -q 'usr/share/plymouth/themes/niebla/niebla.plymouth' "$backup/contenido-nuevo.txt"
grep -q 'usr/share/plymouth/themes/niebla/animation-0001.png' "$backup/contenido-nuevo.txt"
grep -q 'usr/share/plymouth/themes/niebla/throbber-0036.png' "$backup/contenido-nuevo.txt"
grep -q 'plymouth/two-step.so' "$backup/contenido-nuevo.txt"
chmod --reference="$target" "$candidate"
chown --reference="$target" "$candidate"
chcon --reference="$target" "$candidate"
mv -f -- "$candidate" "$target"
install -d -m 0755 /var/lib/niebla-verificacion
printf 'kernel=%s\ntema=niebla\nrecursos=verificados\nresultado=aplicado\n' "$kernel" |
    install -m 0644 /dev/stdin "/var/lib/niebla-verificacion/initramfs-$kernel"
printf '\nInitramfs validado y aplicado. Respaldo: %s\n' "$backup"
