#!/usr/bin/python3
"""Generate the Android icon from Niebla's existing boot identity."""
from pathlib import Path
import sys

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "boot"))
from identity import BACKGROUND_END, render_mark

resources = ROOT / "android/remote/app/src/main/res"
mark = render_mark(phase=4, resolution=6)
symbol = mark.crop(tuple(value * 6 for value in (115, 8, 185, 78)))

# The boot mark is reproduced with transparent padding inside the adaptive icon safe zone.
symbol.resize((256, 256), Image.Resampling.LANCZOS).save(resources / "drawable-nodpi/niebla_symbol.png")
foreground = Image.new("RGBA", (432, 432))
foreground.alpha_composite(symbol.resize((240, 240), Image.Resampling.LANCZOS), (96, 96))
foreground.save(resources / "drawable-nodpi/niebla_adaptive_foreground.png")

legacy = Image.new("RGBA", (192, 192))
draw = ImageDraw.Draw(legacy)
draw.rounded_rectangle((0, 0, 191, 191), radius=42, fill=BACKGROUND_END)
legacy.alpha_composite(symbol.resize((124, 124), Image.Resampling.LANCZOS), (34, 34))
legacy.save(resources / "mipmap-xxxhdpi/niebla_icon.png")
