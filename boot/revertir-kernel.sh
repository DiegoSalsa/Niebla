#!/usr/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
umask 077
[[ $EUID == 0 && $# == 1 ]]
backup="$1"
[[ $backup =~ ^/var/backups/niebla/initramfs\.[A-Za-z0-9._+-]+\.[A-Za-z0-9]+$ && -f $backup/initramfs.img && -f $backup/kernel ]]
kernel=$(<"$backup/kernel")
[[ $kernel =~ ^[A-Za-z0-9._+-]+$ ]]
current="/boot/initramfs-$kernel.img"
[[ -f $current && ! -L $current ]]
lsinitrd "$backup/initramfs.img" >/dev/null
archive=$(mktemp -d "/var/backups/niebla/antes-de-restaurar.$kernel.XXXXXXXX")
cp -a -- "$current" "$archive/initramfs.img"
candidate=$(mktemp "/boot/.niebla-restaurar-$kernel.XXXXXXXX.img")
trap 'rm -f -- "$candidate"' EXIT
cp -a -- "$backup/initramfs.img" "$candidate"
mv -f -- "$candidate" "$current"
rm -f -- "/var/lib/niebla-verificacion/initramfs-$kernel"
printf 'Initramfs restaurado. Estado anterior archivado en %s\n' "$archive"
