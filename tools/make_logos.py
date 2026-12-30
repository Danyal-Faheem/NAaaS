"""Turn downloaded site icons into the small square logos the web app shows next to each Source.

Usage: python -I tools/make_logos.py ICONS OUT      (needs Pillow)

ICONS holds one folder per Source id with the downloaded file in it, whatever its name. OUT gets <id>.png, 64 by 64 pixels.
The logos are the publishers' trademarks, shown only to say which Source an Article is from. Keep them out of the
repository: OUT is data/logos. A Source without a file is shown with the first letter of its name.
"""
import sys
from pathlib import Path

from PIL import Image, ImageChops

SIZE, EDGE = 64, 2
FORMATS = ["PNG", "JPEG", "ICO", "GIF", "WEBP"]
Image.MAX_IMAGE_PIXELS = 40_000_000  # Pillow refuses files above twice this


def trimmed(image):
    """Without the empty border, transparent or in one flat colour."""
    box = image.getchannel("A").getbbox()
    image = image.crop(box) if box else image
    flat = Image.new("RGBA", image.size, image.getpixel((0, 0)))
    corners = {image.getpixel((x, y)) for x in (0, image.width - 1) for y in (0, image.height - 1)}
    box = ImageChops.difference(image.convert("RGB"), flat.convert("RGB")).getbbox()
    white = all(min(c[:3]) > 245 or c[3] == 0 for c in corners)  # a coloured tile keeps its margin
    return image.crop(box) if box and white else image


def logo(path):
    image = Image.open(path, formats=FORMATS)
    if image.format == "ICO":
        image.size = max(image.info["sizes"])
    image.draft("RGB", (1024, 1024))  # a JPEG can be read smaller; no effect on others
    image = image.convert("RGBA")
    image.thumbnail((1024, 1024), Image.LANCZOS)
    image = trimmed(image)
    room = SIZE - 2 * EDGE
    scale = room / max(image.size)
    image = image.resize([max(1, round(n * scale)) for n in image.size], Image.LANCZOS)
    square = Image.new("RGBA", (SIZE, SIZE), (255, 255, 255, 0))
    square.paste(image, ((SIZE - image.width) // 2, (SIZE - image.height) // 2))
    return square


def main(icons, out):
    failed = 0
    for folder in sorted(p for p in Path(icons).iterdir() if p.is_dir()):
        files = [f for f in folder.iterdir() if f.is_file()]
        try:
            [file] = files
            logo(file).save(Path(out) / f"{folder.name}.png", optimize=True)
        except Exception as e:
            failed += 1
            print(f"{folder.name}: {type(e).__name__}: {str(e)[:100]}")
    return failed


if __name__ == "__main__":
    sys.exit(1 if main(*sys.argv[1:3]) else 0)
