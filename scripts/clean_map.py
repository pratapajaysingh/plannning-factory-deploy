"""Create the web copy of the map without the parts the app draws live.

Removed: the green ring under the Griller, the title plate with stars, and the quest card. The app
draws all three in the same places from real data. The paper around the rooms becomes see-through, so the
map can sit on the dark page. The original image in docs/assets is never changed.
Usage: python scripts/clean_map.py  (needs Pillow; the result is already committed)
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
FLOOR = (92, 147, 149)
SHADE = (76, 124, 128)

im = Image.open(ROOT / "docs/assets/planning-factory.png").convert("RGB")
for y in range(262, 294):
    for x in range(414, 474):
        r, g, b = im.getpixel((x, y))
        glow = g - max(r, b)
        if glow > 6:
            under_chair = ((x - 445) / 19) ** 2 + ((y - 274) / 11) ** 2 < 1
            im.putpixel((x, y), SHADE if under_chair else FLOOR)

# Cover the printed HUD with clean paper from right next to it.
paper = im.crop((10, 0, 320, 56))
im.paste(paper, (330, 0))
im.paste(paper, (640, 0))
im.paste(im.crop((0, 560, 172, 628)), (0, 652))

# Cut out the building: everything reachable from the edges through paper becomes see-through.
KEY = (255, 0, 255)
flood = im.copy()
for seed in ((2, 2), (1277, 2), (2, 717), (1277, 717), (640, 5), (640, 715)):
    ImageDraw.floodfill(flood, seed, KEY, thresh=48)
mask = Image.new("L", im.size, 255)
mask.putdata([0 if p == KEY else 255 for p in flood.get_flattened_data()])
mask = mask.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.8))
im.putalpha(mask)
im.save(ROOT / "apps/web/public/planning-factory.png", optimize=True)
