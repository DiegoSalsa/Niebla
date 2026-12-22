#!/usr/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
umask 077

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
backup_root=/var/backups/niebla
cfg=/boot/grub2/grub.cfg
env=/boot/grub2/grubenv
defaults=/etc/default/grub
entry=/etc/grub.d/27_niebla_windows
hooks=("/etc/grub.d/09_niebla_fedora" "/etc/grub.d/10_linux_niebla_end" "$entry"
       "/etc/grub.d/29_niebla_recovery" "/etc/grub.d/99_niebla_recovery_end")
theme=/boot/grub2/themes/niebla
fedora_esp=/boot/efi/EFI/fedora

fail() { printf 'Niebla Boot: %s\n' "$*" >&2; exit 1; }
[[ $EUID == 0 ]] || fail 'Ejecuta este procedimiento desde una terminal de Fedora con sudo.'
[[ $(. /etc/os-release; printf '%s' "$ID") == fedora && $(uname -m) == x86_64 ]] || fail 'Requiere Fedora x86_64.'
[[ -d /sys/firmware/efi/efivars ]] || fail 'La sesión debe haberse iniciado mediante UEFI.'

# La orden inspect no modifica la configuración. El ESP de Windows se monta solo para lectura.
inspect() {
    firmware=$(efibootmgr -v)
    order=$(sed -n 's/^BootOrder: //p' <<< "$firmware")
    fedora_line=$(grep -Ei '^Boot[0-9A-F]{4}\*.*\\EFI\\fedora\\shimx64\.efi' <<< "$firmware") || fail 'No se encontró la entrada activa de shim de Fedora.'
    windows_line=$(grep -Ei '^Boot[0-9A-F]{4}\*.*\\EFI\\Microsoft\\Boot\\bootmgfw\.efi' <<< "$firmware") || fail 'No se encontró Windows Boot Manager.'
    [[ $fedora_line != *$'\n'* && $windows_line != *$'\n'* ]] || fail 'Hay varias entradas de Fedora o de Windows; revisa el firmware.'
    fedora_id=${fedora_line:4:4}
    windows_id=${windows_line:4:4}
    [[ $order =~ ^[0-9A-Fa-f]{4}(,[0-9A-Fa-f]{4})*$ && ,${order^^}, == *,${fedora_id^^},* && ,${order^^}, == *,${windows_id^^},* ]] || fail 'Las dos entradas deben estar en BootOrder.'
    fedora_part=$(sed -nE 's/.*HD\([^,]+,GPT,([[:xdigit:]-]+),.*/\1/p' <<< "$fedora_line")
    windows_part=$(sed -nE 's/.*HD\([^,]+,GPT,([[:xdigit:]-]+),.*/\1/p' <<< "$windows_line")
    [[ -n $fedora_part && -n $windows_part ]] || fail 'No se identificaron los ESP GPT.'
    fedora_device=$(findmnt -nro SOURCE --mountpoint /boot/efi)
    [[ $(lsblk -dnro PARTUUID "$fedora_device") == "${fedora_part,,}" ]] || fail 'El ESP montado no corresponde a shim de Fedora.'
    windows_device=$(readlink -e "/dev/disk/by-partuuid/${windows_part,,}")
    [[ -b $windows_device && $(lsblk -dnro FSTYPE "$windows_device") == vfat && $(lsblk -dnro PARTTYPE "$windows_device") == c12a7328-f81f-11d2-ba4b-00a0c93ec93b ]] || fail 'La entrada de Windows no apunta a un ESP FAT.'
    windows_uuid=$(lsblk -dnro UUID "$windows_device")
    [[ $windows_uuid =~ ^[[:xdigit:]]{4}-[[:xdigit:]]{4}$ ]] || fail 'UUID FAT de Windows inesperado.'
    [[ -f $fedora_esp/shimx64.efi && -f $fedora_esp/grubx64.efi && -f $fedora_esp/grub.cfg ]] || fail 'Faltan los archivos de arranque de Fedora.'
    [[ $(realpath /etc/grub2-efi.cfg) == "$cfg" && -f $cfg && -f $env && ! -L $cfg && ! -L $env ]] || fail 'La configuración de GRUB no utiliza el esquema de Fedora previsto.'
    grep -q 'configfile' "$fedora_esp/grub.cfg" || fail 'No se reconoció el stub EFI de Fedora.'
    secure=$(mokutil --sb-state)
    [[ $secure == *'SecureBoot enabled'* ]] || fail 'Se requiere Secure Boot activo para este procedimiento.'
    grub2-script-check "$cfg"
    shopt -s nullglob
    bls=(/boot/loader/entries/*.conf)
    (( ${#bls[@]} >= 2 )) || fail 'Se requieren las entradas BLS de Fedora y de rescate.'
    grep -qE '^[[:space:]]*blscfg([[:space:]]|$)' "$cfg" || fail 'GRUB no utiliza BLS.'
    grep -qE '^linux[[:space:]].*vmlinuz-0-rescue-' "${bls[@]}" || fail 'No se encontró la entrada BLS de rescate.'
    [[ $(findmnt -nro FSTYPE --mountpoint /boot) == ext4 ]] || fail 'Se esperaba /boot independiente en ext4.'
    # El Windows ESP puede coincidir con el de Fedora, o estar montado previamente.
    windows_mount=$(findmnt -nro TARGET --source "$windows_device" | head -n1 || :)
    if [[ -z $windows_mount ]]; then
        windows_mount=$(mktemp -d /run/niebla-windows.XXXXXXXX)
        mount -o ro,nosuid,nodev,noexec "$windows_device" "$windows_mount" || { rmdir "$windows_mount"; fail 'No se pudo leer el ESP de Windows.'; }
        temporary_mount=$windows_mount
    fi
    windows_loader="$windows_mount/EFI/Microsoft/Boot/bootmgfw.efi"
    [[ -f $windows_loader ]] || fail 'No se encontró el cargador Microsoft en el ESP identificado.'
    printf '%s\n%s\n' "$secure" "$firmware"
    lsblk -o PATH,FSTYPE,UUID,PARTUUID,PARTTYPE,MOUNTPOINTS
    printf '\nConfiguración de GRUB:\n'; cat "$defaults"
    printf '\nEntorno GRUB:\n'; grub2-editenv "$env" list
    printf '\nEntradas BLS:\n'; grep -hE '^(title|linux|grub_class) ' "${bls[@]}"
    printf '\nEntradas estáticas:\n'; grep -E '^[[:space:]]*(menuentry|submenu) ' "$cfg" || :
    printf '\nPlymouth: '; plymouth-set-default-theme
    printf '\nEFI Windows: %s (%s)\n' "$windows_device" "$windows_uuid"
}

cleanup_mount() {
    if [[ -n ${temporary_mount:-} ]]; then
        umount "$temporary_mount" && rmdir "$temporary_mount"
    fi
}

snapshot() {
    local target=$1
    cp -a "$defaults" "$target/default-grub"
    cp -a "$cfg" "$target/grub.cfg"
    cp -a "$env" "$target/grubenv"
    cp -a /boot/loader/entries "$target/bls"
    cp -a "$fedora_esp" "$target/efi-fedora"
    efibootmgr -v > "$target/efibootmgr.txt"
    printf '%s\n' "$order" > "$target/order"
    sha256sum "$windows_loader" > "$target/windows-loader.sha256"
}

restore_files() {
    local from=$1
    # Conserva metadatos y sustituye de forma atómica en el mismo sistema de archivos.
    cp -a "$from/default-grub" "$defaults.niebla-restore"
    mv -fT "$defaults.niebla-restore" "$defaults"
    cp -a "$from/grub.cfg" "$cfg.niebla-restore"
    mv -fT "$cfg.niebla-restore" "$cfg"
    cp -a "$from/grubenv" "$env.niebla-restore"
    mv -fT "$env.niebla-restore" "$env"
    restorecon "$defaults" "$cfg" "$env"
}

apply() {
    for hook in "${hooks[@]}" "$theme"; do
        [[ ! -e $hook && ! -L $hook ]] || fail 'Niebla Boot ya existe. Usa primero la reversión de su respaldo.'
    done
    [[ -x /etc/grub.d/10_linux && -x /etc/grub.d/10_reset_boot_success ]] || fail 'No se encontraron los generadores BLS de Fedora.'
    [[ ! -e $defaults.niebla-restore && ! -e $cfg.niebla-restore && ! -e $env.niebla-restore ]] || fail 'Hay una reversión incompleta.'
    if grep -q '^BootNext:' <<< "$firmware" || grub2-editenv "$env" list | grep -Eq '^(next_entry|menu_show_once|menu_show_once_timeout)=.+'; then
        fail 'Hay un arranque excepcional pendiente; complétalo antes de instalar.'
    fi
    install -d -m 0700 "$backup_root"
    backup=$(mktemp -d "$backup_root/grub.XXXXXXXX")
    snapshot "$backup"
    printf 'Respaldo: %s\n' "$backup"
    candidate=$(mktemp -d /boot/grub2/.niebla.XXXXXXXX)
    # Se elimina únicamente el material creado por esta instalación en caso de fallo.
    rollback_apply() {
        local rc=$?
        trap - EXIT
        if (( rc != 0 )); then
            printf 'La aplicación no terminó; restaurando el respaldo %s.\n' "$backup" >&2
            set +e
            restore_files "$backup"
            rm -f -- "${hooks[@]}"
            if [[ -d $theme ]]; then mv -- "$theme" "$backup/theme-failed"; fi
            if [[ $(efibootmgr | sed -n 's/^BootOrder: //p') != "$order" ]]; then
                efibootmgr -o "$order"
            fi
        fi
        rm -rf -- "$candidate"
        cleanup_mount
        exit "$rc"
    }
    trap rollback_apply EXIT
    python3 "$source_dir/generate.py" "$candidate/theme"
    install -d -m 0755 "$(dirname "$theme")"
    chmod -R a+rX "$candidate/theme"
    mv -- "$candidate/theme" "$theme"
    restorecon -RF "$theme"
    for hook in "$source_dir"/hooks/*; do
        install -m 0755 "$hook" /etc/grub.d/
    done
    # Windows arranca mediante su cargador original, localizado por UUID FAT.
    cat > "$candidate/windows-entry" <<WINDOWS
#!/bin/sh
cat <<'GRUB'
menuentry 'Windows 11' --class niebla-windows --class os --hotkey=w --id niebla-windows {
    insmod part_gpt
    insmod fat
    search --no-floppy --fs-uuid --set=root $windows_uuid
    chainloader /EFI/Microsoft/Boot/bootmgfw.efi
}
GRUB
WINDOWS
    install -m 0755 "$candidate/windows-entry" "$entry"
    restorecon "${hooks[@]}"
    # Mantiene las opciones de kernel existentes y la lectura dinámica de BLS.
    cp -a "$defaults" "$candidate/default-grub"
    cat >> "$candidate/default-grub" <<'SETTINGS'

# Niebla Boot
GRUB_DEFAULT=0
GRUB_TIMEOUT=10
GRUB_TIMEOUT_STYLE=menu
GRUB_TERMINAL_OUTPUT=gfxterm
GRUB_GFXMODE=1280x720,1024x768,auto
GRUB_THEME=/boot/grub2/themes/niebla/theme.txt
GRUB_FONT=
GRUB_DISABLE_OS_PROBER=true
GRUB_SAVEDEFAULT=false
SETTINGS
    mv -fT "$candidate/default-grub" "$defaults"
    restorecon "$defaults"
    # Fedora mantiene el wrapper EFI y las entradas de kernel fuera de este archivo.
    grub2-mkconfig --no-grubenv-update -o "$candidate/grub.cfg"
    grub2-script-check "$candidate/grub.cfg"
    python3 "$source_dir/check_config.py" "$cfg" "$candidate/grub.cfg" "$windows_uuid"
    diff -r "$backup/bls" /boot/loader/entries
    diff -r "$backup/efi-fedora" "$fedora_esp"
    sha256sum -c "$backup/windows-loader.sha256"
    grub2-editenv "$env" unset menu_auto_hide
    chmod --reference="$cfg" "$candidate/grub.cfg"
    chown --reference="$cfg" "$candidate/grub.cfg"
    chcon --reference="$cfg" "$candidate/grub.cfg"
    mv -fT "$candidate/grub.cfg" "$cfg"
    # Solo cambia la prioridad de las entradas existentes; no crea ni borra ninguna.
    new_order=$fedora_id
    IFS=, read -ra boot_ids <<< "$order"
    for id in "${boot_ids[@]}"; do
        [[ ${id^^} == "${fedora_id^^}" ]] || new_order+=,$id
    done
    if [[ ${order^^} != "${new_order^^}" ]]; then efibootmgr -o "$new_order"; fi
    [[ $(efibootmgr | sed -n 's/^BootOrder: //p' | tr '[:lower:]' '[:upper:]') == "${new_order^^}" ]]
    [[ $(mokutil --sb-state) == "$secure" ]]
    grub2-script-check "$cfg"
    diff -r "$backup/bls" /boot/loader/entries
    diff -r "$backup/efi-fedora" "$fedora_esp"
    sha256sum -c "$backup/windows-loader.sha256"
    printf '%s\n' "$new_order" > "$backup/applied-order"
    sha256sum "$defaults" "$cfg" "${hooks[@]}" > "$backup/applied.sha256"
    printf 'Niebla Boot aplicado. Respaldo: %s\n' "$backup"
    printf 'La prueba de arranque se completa al reiniciar y comprobar ambos sistemas.\n'
    printf 'Si la placa recupera la prioridad de Windows, revisa las prioridades UEFI de discos en la BIOS (consulta docs/arranque.md).\n'
}

revert() {
    local from=${1:?Indica la ruta exacta del respaldo}
    [[ $from =~ ^/var/backups/niebla/grub\.[A-Za-z0-9]+$ && -f $from/applied.sha256 && -f $from/order ]] || fail 'Respaldo inválido o instalación no completada.'
    grub2-script-check "$from/grub.cfg"
    sha256sum -c "$from/applied.sha256" || fail 'GRUB cambió después de instalar; revisa los cambios antes de restaurar.'
    original_order=$(< "$from/order")
    applied_order=$(< "$from/applied-order")
    # Algunos firmwares vuelven a establecer el orden anterior al reiniciar.
    [[ ${order^^} == "${applied_order^^}" || ${order^^} == "${original_order^^}" ]] || fail 'El orden UEFI cambió después de instalar.'
    current=$(mktemp -d "$backup_root/grub-antes-de-revertir.XXXXXXXX")
    snapshot "$current"
    install -d -m 0700 "$current/hooks"
    cp -a "${hooks[@]}" "$current/hooks/"
    cp -a "$theme" "$current/theme"
    # Si falla la restauración, vuelve al estado que acabamos de guardar.
    revert_failed() {
        local rc=$?
        if (( rc != 0 )); then
            set +e
            restore_files "$current"
            cp -a "$current/hooks/"* /etc/grub.d/
            if [[ ! -d $theme ]]; then cp -a "$current/theme" "$theme"; fi
            efibootmgr -o "$order"
        fi
        cleanup_mount
        exit "$rc"
    }
    trap revert_failed EXIT
    restore_files "$from"
    rm -- "${hooks[@]}"
    mv -- "$theme" "$current/removed-theme"
    if [[ ${order^^} != "${original_order^^}" ]]; then efibootmgr -o "$original_order"; fi
    grub2-script-check "$cfg"
    [[ $(efibootmgr | sed -n 's/^BootOrder: //p') == "$original_order" ]]
    [[ $(mokutil --sb-state) == "$secure" ]]
    printf 'Restaurado. Copia del estado reemplazado: %s\n' "$current"
}

trap cleanup_mount EXIT
case ${1:-inspect} in
    inspect) inspect ;;
    apply|revert)
        # Serializa las operaciones de Niebla Boot.
        exec 9>/run/lock/niebla-boot.lock
        flock -n 9 || fail 'Hay otra operación de Niebla Boot en ejecución.'
        inspect
        if [[ $1 == apply ]]; then apply; else revert "${2:-}"; fi
        ;;
    *) fail 'Uso: manage.sh [inspect|apply|revert RUTA_DEL_RESPALDO]' ;;
esac
