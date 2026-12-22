#!/usr/bin/bash
set -euo pipefail
umask 077
[[ $EUID -eq 0 ]] || { printf 'Este paso debe ejecutarse con sudo.\n' >&2; exit 1; }
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ $(systemctl show display-manager.service -p Id --value) == "plasmalogin.service" ]] || exit 1
kernel=$(uname -r)
[[ $kernel =~ ^[A-Za-z0-9._+-]+$ ]]
boot_image="/boot/initramfs-$kernel.img"
[[ -f $boot_image && ! -L $boot_image ]]
plugin=/usr/lib64/plymouth/two-step.so
[[ -e $plugin ]]
themes=/usr/share/plymouth/themes/niebla
wall=/usr/share/wallpapers/Niebla-acceso.jpg
for file in "$themes" "$wall"; do
  [[ ! -e $file ]] || { printf 'Ya existe %s.\n' "$file" >&2; exit 1; }
done
install -d -m 0700 /var/backups/niebla
backup=$(mktemp -d /var/backups/niebla/inicio.XXXXXXXX)
printf '%s\n' "$kernel" > "$backup/kernel"
plymouth-set-default-theme > "$backup/tema"
if [[ -f /etc/plymouth/plymouthd.conf ]]; then cp -a /etc/plymouth/plymouthd.conf "$backup/"; fi
cp -a -- "$boot_image" "$backup/initramfs.img"
candidate=$(mktemp "/boot/.niebla-$kernel.XXXXXXXX.img")
rollback() {
  rc=$?
  if [[ $rc != 0 ]]; then
    if [[ -f $backup/plymouthd.conf ]]; then cp -a "$backup/plymouthd.conf" /etc/plymouth/plymouthd.conf; fi
    if [[ -f $backup/acceso/aplicado.conf ]]; then
      "$source_dir/acceso.sh" revert "$backup/acceso"
    fi
    rm -f -- "$wall"
    if [[ -d $themes ]]; then find "$themes" -maxdepth 1 -type f -delete; rmdir "$themes" || :; fi
    printf 'Se conservó el inicio anterior. Respaldo: %s\n' "$backup" >&2
  fi
  rm -f -- "$candidate"
}
trap rollback EXIT
install -d -m 0755 "$themes"
install -m 0644 "$source_dir"/niebla/* "$themes/"
install -m 0644 "$source_dir/Niebla-acceso.jpg" "$wall"
restorecon -RF "$themes" "$wall"
plymouth-set-default-theme niebla
# Construir y comprobar la imagen antes de sustituir la del kernel en uso.
dracut --force "$candidate" "$kernel"
lsinitrd "$candidate" > "$backup/contenido-nuevo.txt"
grep -q 'usr/share/plymouth/themes/niebla/niebla.plymouth' "$backup/contenido-nuevo.txt"
grep -q 'plymouth/two-step.so' "$backup/contenido-nuevo.txt"
chmod --reference="$boot_image" "$candidate"
chown --reference="$boot_image" "$candidate"
chcon --reference="$boot_image" "$candidate" || restorecon "$candidate"
install -d -m 0755 /var/lib/niebla-verificacion
"$source_dir/acceso.sh" apply "$backup/acceso"
mv -f -- "$candidate" "$boot_image"
trap - EXIT
printf 'kernel=%s\ntema=niebla\nlogin=plasmalogin\nresultado=aplicado\n' "$kernel" | install -m 0644 /dev/stdin /var/lib/niebla-verificacion/inicio
printf 'Aplicado. La próxima vez que arranques verás el tema nuevo.\nRespaldo: %s\n' "$backup"
