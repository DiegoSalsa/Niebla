#!/usr/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
umask 077

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
config=/etc/plasmalogin.conf
backup_root=/var/backups/niebla
wall=/usr/share/wallpapers/Niebla-acceso.jpg
wall_group=(--group Greeter --group Wallpaper --group org.kde.image --group General)
fail() { printf 'Acceso de Niebla: %s\n' "$*" >&2; exit 1; }

[[ $EUID == 0 ]] || fail 'Ejecuta este procedimiento con sudo.'
[[ $(systemctl show display-manager.service -p Id --value) == plasmalogin.service ]] || fail 'Plasma Login Manager debe ser el gestor de acceso.'
[[ -f $config && ! -L $config ]] || fail "No se reconoce $config."
exec 9>/run/lock/niebla-acceso.lock
flock 9

candidate=$(mktemp -d /etc/.niebla-acceso.XXXXXXXX)
trap 'if [[ -f $candidate/plasmalogin.conf ]]; then unlink "$candidate/plasmalogin.conf"; fi; rmdir "$candidate"' EXIT

case ${1:-apply} in
    apply)
        [[ -f $wall ]] || fail "Falta el fondo instalado en $wall."
        preset="$source_dir/plasmalogin.conf"
        plugin=$(kreadconfig6 --file "$preset" --group Greeter --key WallpaperPluginId)
        image=$(kreadconfig6 --file "$preset" "${wall_group[@]}" --key Image)
        fill=$(kreadconfig6 --file "$preset" "${wall_group[@]}" --key FillMode)
        [[ $plugin == org.kde.image && $image == "file://$wall" && $fill == 2 ]] || fail 'El ajuste de acceso del proyecto está incompleto.'

        cp -a -- "$config" "$candidate/plasmalogin.conf"
        update() { kwriteconfig6 --file "$candidate/plasmalogin.conf" "$@"; }
        update --group Greeter --key WallpaperPluginId "$plugin"
        update "${wall_group[@]}" --key Image "$image"
        # Fedora también define PreviewImage como valor predeterminado del plugin.
        update "${wall_group[@]}" --key PreviewImage "$image"
        update "${wall_group[@]}" --key FillMode "$fill"

        if cmp -s "$config" "$candidate/plasmalogin.conf"; then
            printf 'El fondo de Niebla ya está configurado.\n'
            exit 0
        fi
        install -d -m 0700 "$backup_root"
        if [[ -n ${2:-} ]]; then
            [[ $2 =~ ^/var/backups/niebla/inicio\.[A-Za-z0-9]+/acceso$ ]] || fail 'Ruta de respaldo no válida.'
            mkdir -- "$2"
            backup=$2
        else
            backup=$(mktemp -d "$backup_root/acceso.XXXXXXXX")
        fi
        cp -a -- "$config" "$backup/original.conf"
        cp -a -- "$candidate/plasmalogin.conf" "$backup/aplicado.conf"
        ;;
    revert)
        backup=${2:-}
        [[ $backup =~ ^/var/backups/niebla/(acceso\.[A-Za-z0-9]+|inicio\.[A-Za-z0-9]+/acceso)$ && -f $backup/original.conf && -f $backup/aplicado.conf ]] || fail 'Indica la ruta exacta del respaldo de acceso.'
        if cmp -s "$config" "$backup/original.conf"; then
            printf 'El archivo de acceso ya coincide con el respaldo.\n'
            exit 0
        fi
        cmp -s "$config" "$backup/aplicado.conf" || fail 'La configuración de acceso cambió después de aplicar Niebla. Revisa el respaldo antes de restaurarla.'
        cp -a -- "$backup/original.conf" "$candidate/plasmalogin.conf"
        ;;
    *) fail 'Uso: acceso.sh [apply | revert RUTA_DEL_RESPALDO]' ;;
esac

# La copia conserva los permisos y el propietario del archivo activo.
chmod --reference="$config" "$candidate/plasmalogin.conf"
chown --reference="$config" "$candidate/plasmalogin.conf"
chcon --reference="$config" "$candidate/plasmalogin.conf"
mv -fT -- "$candidate/plasmalogin.conf" "$config"
printf 'Configuración de acceso actualizada. Respaldo: %s\n' "$backup"
