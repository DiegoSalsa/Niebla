#!/usr/bin/bash
set -euo pipefail
umask 077
[[ $EUID -eq 0 ]] || { printf 'Ejecuta con sudo y pasa la ruta del respaldo.\n' >&2; exit 2; }
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
backup=${1:-$(find /var/backups/niebla -maxdepth 1 -type d -name 'inicio.*' -printf '%T@ %p\n' |
    sort -nr | sed -n '1s/^[^ ]* //p')}
[[ $backup =~ ^/var/backups/niebla/inicio\.[A-Za-z0-9]+$ && -f $backup/kernel && -f $backup/initramfs.img ]]
kernel=$(<"$backup/kernel")
[[ $kernel =~ ^[A-Za-z0-9._+-]+$ ]]
bootimg="/boot/initramfs-$kernel.img"
[[ -f $bootimg && ! -L $bootimg ]]
lsinitrd "$backup/initramfs.img" >/dev/null
current=$(mktemp -d /var/backups/niebla/antes-de-revertir.XXXXXXXX)
cp -a "$bootimg" "$current/initramfs.img"
cp -a /etc/plymouth/plymouthd.conf "$current/" || :
tmp=$(mktemp "/boot/.niebla-reversion-$kernel.XXXXXXXX.img")
trap 'rm -f -- "$tmp"' EXIT
cp -a "$backup/initramfs.img" "$tmp"
lsinitrd "$tmp" >/dev/null
if [[ -d $backup/acceso ]]; then
    "$source_dir/acceso.sh" revert "$backup/acceso"
fi
if [[ -f $backup/plymouthd.conf ]]; then
    cp -a "$backup/plymouthd.conf" /etc/plymouth/plymouthd.conf
else
    plymouth-set-default-theme "$(<"$backup/tema")"
fi
for path in /etc/plasmalogin.conf.d/80-niebla.conf /usr/share/wallpapers/Niebla-acceso.jpg /usr/share/plymouth/themes/niebla; do
    if [[ -e $path ]]; then mv -- "$path" "$current/"; fi
done
mv -- "$tmp" "$bootimg"
rm -f -- /var/lib/niebla-verificacion/inicio
printf 'Inicio restaurado para %s. El estado anterior a revertir está en %s.\n' "$kernel" "$current"
