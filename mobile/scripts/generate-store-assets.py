"""Generate local store artwork from the existing AGROVERSE brand assets.
Requires Pillow. Review artwork before using it in a store listing.
"""
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
STORE = ROOT / "store" / "assets"
STORE.mkdir(parents=True, exist_ok=True)
RESAMPLE = Image.Resampling.LANCZOS
GREEN = (37, 75, 53)
IVORY = (247, 246, 241)
GOLD = (216, 166, 85)
original = Image.open(ASSETS / "icon.png").convert("RGB")
original.resize((1024, 1024), RESAMPLE).save(ASSETS / "ios-icon.png")
original.convert("RGBA").resize((512, 512), RESAMPLE).save(STORE / "google-play-icon.png", optimize=True)

# The existing artwork has a uniform green background. Isolate its symbol for
# Android's adaptive foreground and the native splash screen.
background = Image.new("RGB", original.size, GREEN)
difference = ImageChops.difference(original, background)
mask = difference.convert("L").point(lambda p: 0 if p < 5 else min(255, (p - 5) * 20))
mark = original.convert("RGBA")
mark.putalpha(mask)
mark = mark.crop(mask.getbbox())
scale = 650 / max(mark.size)
mark = mark.resize((round(mark.width * scale), round(mark.height * scale)), RESAMPLE)
foreground = Image.new("RGBA", (1024, 1024))
foreground.alpha_composite(mark, ((1024-mark.width)//2, (1024-mark.height)//2))
foreground.save(ASSETS / "android-icon-foreground.png")
foreground.save(ASSETS / "splash-mark.png")

def font(size, bold=False):
    choices = ["C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for name in choices:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)

canvas = Image.new("RGB", (1024, 500), GREEN)
hero = Image.open(ASSETS / "hero-sourcing.webp").convert("RGB")
photo = ImageOps.fit(hero, (555, 500), method=RESAMPLE, centering=(0.77, 0.5))
canvas.paste(photo, (469, 0))
blend = Image.new("RGBA", canvas.size)
draw = ImageDraw.Draw(blend)
for x in range(390, 660):
    alpha = round(255 * (660-x) / 270)
    draw.line((x, 0, x, 499), fill=(*GREEN, alpha))
canvas = Image.alpha_composite(canvas.convert("RGBA"), blend)
draw = ImageDraw.Draw(canvas)
small = Image.open(ASSETS / "android-icon-foreground.png").resize((68, 68), RESAMPLE)
canvas.alpha_composite(small, (42, 46))
draw = ImageDraw.Draw(canvas)
draw.text((116, 61), "AGROVERSE AI", font=font(26, True), fill=IVORY)
draw.text((46, 169), "Agricultural", font=font(48, True), fill=IVORY)
draw.text((46, 224), "trade workspace", font=font(48, True), fill=IVORY)
draw.line((48, 318, 105, 318), fill=GOLD, width=4)
draw.text((46, 342), "Source. Research. Connect.", font=font(23), fill=IVORY)
canvas.convert("RGB").save(STORE / "google-play-feature.png", optimize=True)
print("Generated RGB 1024×1024 iOS icon, transparent 1024×1024 Android foreground and splash, RGB 1024×500 feature graphic.")
