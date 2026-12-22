from pathlib import Path
import sys
from PIL import Image

from identity import BACKGROUND_START, render_mark

path = Path(sys.argv[1])
assets = [render_mark(phase) for phase in range(36)]
for phase, frame in enumerate(assets, 1):
    frame.save(path / f"throbber-{phase:04}.png", optimize=True)

for index, frame in enumerate(sorted(path.glob("animation-*.png"))):
    assets[index % len(assets)].save(frame, optimize=True)

for asset in (path/"header-image.png",path/"watermark.png"):
    if asset.exists():
        Image.new("RGBA", (1,1)).save(asset)

background = Image.new("RGB", (760,428), BACKGROUND_START)
proof = []
for frame in assets:
    canvas = background.copy()
    canvas.paste(frame, ((760-300)//2,(428-132)//2),frame)
    proof.append(canvas)
proof[0].save(path.parent/"Niebla-Plymouth-vista.gif",save_all=True,append_images=proof[1:],duration=46,loop=0)
