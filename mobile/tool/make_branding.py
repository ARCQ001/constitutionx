"""Draw the ConstitutionX mark, launcher icons and splash images (no network, no AI).

    python tool/make_branding.py      # from mobile/, with Pillow installed

An original mark, not the State Emblem (its use is restricted by law): an Ashoka-navy tile, a
serif "CX" in parchment ink set in the bundled Playfair Display, and a saffron bar beneath it.
Writes assets/branding/emblem.png (in-app header), the legacy launcher icons, the adaptive-icon
foreground, and the splash images for both themes.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "android/app/src/main/res"
NAVY = (14, 28, 47, 255)
PARCHMENT = (251, 249, 245, 255)
SAFFRON = (230, 92, 0, 255)
FONT = ROOT / "assets/fonts/PlayfairDisplay-Bold.ttf"
DENSITIES = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}


def mark(
    size: int, *, tile: bool, round_tile: bool = False, scale: float = 1.0, ink=None
) -> Image.Image:
    """The mark on a transparent canvas; ``tile`` draws the navy rounded square behind it."""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if tile:
        radius = size // 2 if round_tile else int(size * 0.22)
        draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=NAVY)
    ink = ink or (PARCHMENT if tile else NAVY)
    font = ImageFont.truetype(str(FONT), int(size * 0.46 * scale))
    box = draw.textbbox((0, 0), "CX", font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    x = (size - w) / 2 - box[0]
    y = (size - h) / 2 - box[1] - size * 0.05 * scale
    draw.text((x, y), "CX", font=font, fill=ink)
    bar_w, bar_h = w * 0.62, max(2, size * 0.035 * scale)
    top = y + box[3] + size * 0.05 * scale
    draw.rounded_rectangle(
        ((size - bar_w) / 2, top, (size + bar_w) / 2, top + bar_h),
        radius=bar_h / 2,
        fill=SAFFRON,
    )
    return image


def main() -> None:
    branding = ROOT / "assets/branding"
    branding.mkdir(parents=True, exist_ok=True)
    mark(512, tile=True).save(branding / "emblem.png")
    for name, factor in DENSITIES.items():
        folder = RES / f"mipmap-{name}"
        folder.mkdir(exist_ok=True)
        mark(int(48 * factor), tile=True).save(folder / "ic_launcher.png")
        mark(int(48 * factor), tile=True, round_tile=True).save(folder / "ic_launcher_round.png")
        # Adaptive icon foreground: 108 dp canvas, the mark inside the 66 dp safe zone.
        mark(int(108 * factor), tile=False, scale=0.6, ink=PARCHMENT).save(folder / "ic_launcher_foreground.png")
        # Splash: the tile at 96 dp, centred by the launch drawable.
        mark(int(96 * factor), tile=True).save(folder / "launch_mark.png")
    print("branding written")


if __name__ == "__main__":
    main()
