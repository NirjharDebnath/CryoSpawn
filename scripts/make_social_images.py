"""Make the small images that link previews and home-screen icons use.

Reads the full-size artwork in assets/ and writes web-sized copies to
public_website/assets/social/:

    cover.jpg             1200x630 link preview (Open Graph and Twitter cards)
    logo-512.png          512x512 square logo
    apple-touch-icon.png  180x180 home-screen icon on a white background

Usage: python scripts/make_social_images.py   (needs Pillow)
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets"
OUT = ROOT / "public_website" / "assets" / "social"

COVER_SIZE = (1200, 630)


def make_cover() -> None:
    banner = Image.open(SRC / "banner.png").convert("RGB")
    width, height = COVER_SIZE

    # Background: the banner scaled to fill the frame and blurred, so the
    # bands above and below the banner blend into it.
    scale = max(width / banner.width, height / banner.height)
    background = banner.resize((round(banner.width * scale), round(banner.height * scale)), Image.LANCZOS)
    left = (background.width - width) // 2
    top = (background.height - height) // 2
    background = background.crop((left, top, left + width, top + height)).filter(ImageFilter.GaussianBlur(28))

    # Foreground: the whole banner at full width, centered, nothing cropped.
    # Its top and bottom edges fade into the background so no seam shows.
    fg_height = round(banner.height * width / banner.width)
    foreground = banner.resize((width, fg_height), Image.LANCZOS)
    fade = 48
    mask = Image.new("L", (width, fg_height), 255)
    draw = ImageDraw.Draw(mask)
    for y in range(fade):
        alpha = round(255 * y / fade)
        draw.line([(0, y), (width, y)], fill=alpha)
        draw.line([(0, fg_height - 1 - y), (width, fg_height - 1 - y)], fill=alpha)
    background.paste(foreground, (0, (height - fg_height) // 2), mask)

    background.save(OUT / "cover.jpg", "JPEG", quality=86, optimize=True, progressive=True)


def make_logos() -> None:
    logo = Image.open(SRC / "logo-minimal.png").convert("RGBA")
    logo_512 = logo.resize((512, 512), Image.LANCZOS)
    logo_512.quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(OUT / "logo-512.png", optimize=True)

    icon = Image.new("RGBA", (180, 180), (255, 255, 255, 255))
    icon.alpha_composite(logo.resize((180, 180), Image.LANCZOS))
    icon.convert("RGB").save(OUT / "apple-touch-icon.png", optimize=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    make_cover()
    make_logos()
    for path in sorted(OUT.iterdir()):
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
