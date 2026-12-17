from math import cos, pi, sin
from pathlib import Path
import sys
from PIL import Image, ImageDraw, ImageFont

path = Path(sys.argv[1])
scale = 3
size = (300, 132)
font_name = "/usr/share/fonts/abattis-cantarell-fonts/Cantarell-Regular.otf"
font = ImageFont.truetype(font_name, 23 * scale)
assets = []

for phase in range(36):
    image = Image.new("RGBA", tuple(v * scale for v in size))
    shape = ImageDraw.Draw(image)
    x, y = 150 * scale, 43 * scale
    radius = 32 * scale
    outline = (x - radius, y - radius, x + radius, y + radius)
    shape.arc(outline, 0, 359, fill=(95, 69, 138, 125), width=scale)
    for i in range(44):
        angle = phase * 10 - i * 1.5
        weight = 1 - i / 44
        tint = (int(164 + weight * 72), int(128 + weight * 63), 247, int(225 * weight))
        shape.arc(outline, angle, angle + 2.4, fill=tint, width=2 * scale)
    pulse = (1 + cos(phase * 2 * pi / 36)) / 2
    mark = (236, int(205 + 19 * pulse), 247, 250)
    shape.line([(137*scale, 56*scale), (137*scale, 31*scale),
                (163*scale, 56*scale), (163*scale, 31*scale)], fill=mark, width=2*scale, joint="curve")
    for a in (118, 182):
        wave_y = y + sin(phase * 2 * pi / 36 + a) * scale
        shape.line([(a*scale, wave_y), ((a+6)*scale, wave_y)], fill=(183,148,219,170), width=scale)
    shape.text((x, 105*scale), "N I E B L A", anchor="mm", fill=(222,209,236,255), font=font)
    final = image.resize(size, Image.Resampling.LANCZOS)
    assets.append(final)
    final.save(path / f"throbber-{phase + 1:04}.png", optimize=True)

for index, frame in enumerate(sorted(path.glob("animation-*.png"))):
    assets[index % len(assets)].save(frame, optimize=True)

for asset in (path/"header-image.png",path/"watermark.png"):
    if asset.exists():
        Image.new("RGBA", (1,1)).save(asset)

background = Image.new("RGB", (760,428), "#171320")
proof = []
for frame in assets:
    canvas = background.copy()
    canvas.paste(frame, ((760-300)//2,(428-132)//2),frame)
    proof.append(canvas)
proof[0].save(path.parent/"Niebla-Plymouth-vista.gif",save_all=True,append_images=proof[1:],duration=46,loop=0)
