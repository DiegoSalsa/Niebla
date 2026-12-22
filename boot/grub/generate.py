#!/usr/bin/python3
"""Prepara los recursos GRUB y una vista local a la resolución recomendada."""
import argparse
from pathlib import Path
import shutil
import sys

from PIL import Image, ImageColor, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from identity import ACCENT, BACKGROUND_END, BACKGROUND_START, FONT_PATH, render_mark

SIZE = (1280, 720)
FEDORA_ICON = Path('/usr/share/pixmaps/fedora-logo.ico')


def background():
    width, height = SIZE
    start, middle, end = map(ImageColor.getrgb, (BACKGROUND_START, '#1d1727', BACKGROUND_END))
    gradient = Image.new('RGB', (1, height))
    for y in range(height):
        position = y / (height - 1)
        if position < .2:
            first, last, weight = start, middle, position / .2
        elif position > .85:
            first, last, weight = middle, end, (position - .85) / .15
        else:
            first, last, weight = middle, middle, 0
        gradient.putpixel((0, y), tuple(round(a + (b - a) * weight) for a, b in zip(first, last)))
    return gradient.resize(SIZE)


def box_assets(dest, name, fill, border, radius=12):
    # Un marco de nueve regiones conserva los bordes redondeados al cambiar de resolución.
    edge = radius + 1
    size = edge * 2 + 1
    source = Image.new('RGBA', (size * 3, size * 3))
    ImageDraw.Draw(source).rounded_rectangle((0, 0, size * 3 - 1, size * 3 - 1),
        radius=radius * 3, fill=fill, outline=border, width=3)
    source = source.resize((size, size), Image.Resampling.LANCZOS)
    bounds = (0, edge, edge + 1, size)
    for y, vertical in enumerate(('n', '', 's')):
        for x, horizontal in enumerate(('w', '', 'e')):
            suffix = vertical + horizontal or 'c'
            source.crop((bounds[x], bounds[y], bounds[x+1], bounds[y+1])).save(dest / f'{name}_{suffix}.png')


def icons(dest):
    dest.mkdir()
    with Image.open(FEDORA_ICON) as image:
        image.convert('RGBA').resize((64, 64), Image.Resampling.LANCZOS).save(dest / 'fedora.png')
    window = Image.new('RGBA', (64, 64))
    draw = ImageDraw.Draw(window)
    for x in (8, 34):
        for y in (8, 34):
            draw.rectangle((x, y, x+21, y+21), fill='#9dc9ff')
    window.save(dest / 'windows.png')
    firmware = Image.new('RGBA', (64, 64))
    draw = ImageDraw.Draw(firmware)
    draw.rounded_rectangle((15, 15, 49, 49), radius=5, outline='#cbbbdc', width=4)
    draw.rectangle((26, 26, 38, 38), fill='#cbbbdc')
    for i in (22, 32, 42):
        for a, b in (((i, 6), (i, 15)), ((i, 49), (i, 58)), ((6, i), (15, i)), ((49, i), (58, i))):
            draw.line((a, b), fill='#cbbbdc', width=3)
    for name in ('uefi', 'efi', 'firmware'):
        firmware.save(dest / f'{name}.png')


def cards(dest, normal_icons):
    """El icono de cada entrada compone las dos tarjetas y resalta la seleccionada."""
    dest.mkdir()
    font = ImageFont.truetype(str(FONT_PATH), 26 * 3)
    small_font = ImageFont.truetype(str(FONT_PATH), 16 * 3)
    for selected in ('fedora', 'windows', 'recovery'):
        panel = Image.new('RGBA', (660 * 3, 238 * 3))
        draw = ImageDraw.Draw(panel)
        for system, title, x in (('fedora', 'Fedora', 12), ('windows', 'Windows 11', 356)):
            active = selected == system
            rect = tuple(v * 3 for v in (x, 2, x+292, 204))
            draw.rounded_rectangle(rect, radius=22*3, fill='#362746' if active else '#211b2d',
                                   outline='#c6a4ee' if active else '#493c58', width=2*3 if active else 3)
            with Image.open(normal_icons / f'{system}.png') as icon:
                logo = icon.convert('RGBA').resize((84*3, 84*3), Image.Resampling.LANCZOS)
            panel.alpha_composite(logo, ((x+104)*3, 35*3))
            draw.text(((x+146)*3, 145*3), title, font=font,
                      fill='#f7eefe' if active else '#cbbbdc', anchor='mm')
            if active:
                draw.rounded_rectangle(((x+126)*3, 174*3, (x+166)*3, 177*3), radius=2*3, fill=ACCENT)
        if selected == 'recovery':
            draw.text((330*3, 224*3), 'Recuperación seleccionada', font=small_font, fill=ACCENT, anchor='mm')
        panel.resize((660, 238), Image.Resampling.LANCZOS).save(dest / f'niebla-{selected}.png', optimize=True)


def preview(dest, output):
    """Representación de la composición con Fedora seleccionado."""
    with Image.open(dest / 'background.png') as image:
        canvas = image.convert('RGBA')
    with Image.open(dest / 'mark.png') as mark:
        canvas.alpha_composite(mark, (490, int(720 * .09)))
    with Image.open(dest / 'icons/niebla-fedora.png') as panel:
        canvas.alpha_composite(panel, (310, 720-455))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(str(FONT_PATH), 20)
    draw.text((640, 580), 'Inicio automático en 10 s', font=font, fill=ACCENT, anchor='mm')
    with Image.open(dest / 'navigation.png') as navigation:
        canvas.alpha_composite(navigation, (340, 720-54))
    canvas.convert('RGB').save(output, optimize=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--preview', type=Path)
    args = parser.parse_args()
    dest = args.directory
    dest.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(Path(__file__).with_name('theme.txt'), dest / 'theme.txt')
    background().save(dest / 'background.png', optimize=True)
    render_mark(phase=4).save(dest / 'mark.png', optimize=True)
    navigation = Image.new('RGBA', (600 * 3, 28 * 3))
    font = ImageFont.truetype(str(FONT_PATH), 20 * 3)
    ImageDraw.Draw(navigation).text((300 * 3, 14 * 3),
        '↑ ↓  Seleccionar    ·    Intro  Iniciar    ·    R  Recuperación',
        font=font, fill='#a99ab8', anchor='mm')
    navigation.resize((600, 28), Image.Resampling.LANCZOS).save(dest / 'navigation.png', optimize=True)
    box_assets(dest, 'row', '#211b2d', '#352b45', radius=6)
    box_assets(dest, 'selected', '#3b2c51', '#a981d9', radius=6)
    box_assets(dest, 'terminal', BACKGROUND_START, '#564467')
    box_assets(dest, 'scrollbar', '#352b45', '#352b45', radius=2)
    box_assets(dest, 'thumb', '#a981d9', '#a981d9', radius=2)
    recovery = dest / 'recovery'
    recovery.mkdir()
    shutil.copyfile(Path(__file__).with_name('recovery.txt'), recovery / 'theme.txt')
    for asset in dest.glob('*.png'):
        shutil.copyfile(asset, recovery / asset.name)
    icons(recovery / 'icons')
    cards(dest / 'icons', recovery / 'icons')
    if args.preview:
        preview(dest, args.preview)


if __name__ == '__main__':
    main()
