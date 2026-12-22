#!/usr/bin/python3
"""Comprueba invariantes de la configuración candidata antes de instalarla."""
import re
import sys
from pathlib import Path


def check(old, new, windows_uuid):
    def require(condition, message):
        if not condition:
            raise ValueError(message)

    menu = re.compile(r'^\s*(?:menuentry|submenu) .*$', re.MULTILINE)
    primary = new.find("submenu 'Fedora' --class niebla-fedora")
    windows = new.find("menuentry 'Windows 11' --class niebla-windows")
    recovery = new.find("submenu 'Recuperación' --class niebla-recovery")
    require(0 <= primary < windows < recovery, 'Falta el orden Fedora, Windows y recuperación')
    require(re.search(r'^\s*blscfg\s*$', new[primary:windows], re.MULTILINE), 'Fedora debe leer BLS dinámicamente')
    require(re.search(r'^\s*blscfg\s*$', new[recovery:], re.MULTILINE), 'La recuperación debe conservar BLS')
    require('set timeout=0' in new[primary:windows], 'Fedora debe iniciarse directamente')
    require('set timeout=-1' in new[recovery:], 'La recuperación debe esperar al usuario')
    require('--hotkey=r' in new[recovery:], 'Falta el acceso a recuperación')
    require(re.search(r'\bset default=["\']?0["\']?(?:\s|$)', new), 'Falta el sistema predeterminado')
    require(re.search(r'\bset timeout=10\b', new), 'Falta la espera de 10 segundos')
    require(re.search(r'\bset timeout_style=menu\b', new), 'Falta el menú visible')
    require('/niebla/theme.txt' in new and 'gfxterm' in new, 'Falta el tema gráfico')
    require('loadfont unicode' in new or ('font=unicode' in new and 'loadfont $font' in new),
            'Falta la fuente integrada firmada de GRUB')
    require('/niebla/niebla.pf2' not in new, 'Secure Boot requiere evitar fuentes externas')
    require(new.count('--id niebla-windows') == 1, 'La entrada de Windows debe ser única')
    require(new.count('chainloader /EFI/Microsoft/Boot/bootmgfw.efi') == 1, 'El cargador de Windows debe ser único')
    require(f'search --no-floppy --fs-uuid --set=root {windows_uuid}' in new, 'UUID EFI de Windows incorrecto')
    # Las entradas de recuperación, firmware y otras personalizaciones deben sobrevivir.
    for line in menu.findall(old):
        if 'windows' not in line.casefold():
            require(line.strip() in new, f'Entrada previa ausente: {line.strip()}')


if __name__ == '__main__':
    try:
        check(Path(sys.argv[1]).read_text(), Path(sys.argv[2]).read_text(), sys.argv[3])
    except ValueError as exc:
        sys.exit(f'Niebla Boot: {exc}')
    print('Configuración candidata verificada.')
