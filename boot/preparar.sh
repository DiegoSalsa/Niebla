#!/usr/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
umask 077
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
dest=${1:?Indica un directorio de trabajo vacío}
test -d /usr/share/plymouth/themes/spinner
if [[ -e "$dest/niebla" ]]; then
   printf 'El directorio ya contiene una preparación de Niebla.\n' >&2
   exit 1
fi
install -d "$dest/niebla"
# Dependencias gráficos de Fedora. No se distribuyen copias junto al repositorio.
for name in bullet.png capslock.png entry.png keyboard.png keymap-render.png lock.png watermark.png; do
    install -m 0644 "/usr/share/plymouth/themes/spinner/$name" "$dest/niebla/$name"
done
for index in $(seq -w 0001 0036); do touch "$dest/niebla/animation-$index.png"; done
python3 "$source_dir/generate.py" "$dest/niebla"
install -m 0644 "$source_dir/niebla.plymouth" "$dest/niebla/"
install -m 0644 "$source_dir/plasmalogin.conf" "$dest/"
install -m 0755 "$source_dir/aplicar.sh" "$source_dir/revertir.sh" "$source_dir/acceso.sh" "$dest/"
install -m 0644 "$source_dir/../plasma/local.niebla.horas/contents/ui/crepusculo.jpg" "$dest/Niebla-acceso.jpg"
