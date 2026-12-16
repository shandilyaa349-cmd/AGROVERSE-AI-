"""Build small, local WebP thumbnails. Requires Pillow in the backend venv."""

from pathlib import Path

from PIL import Image, ImageOps

root = Path(__file__).resolve().parents[1] / "frontend" / "public"
out = root / "thumbs"
out.mkdir(exist_ok=True)
sources = [(p.stem, p) for p in root.glob("commodity-*.webp")]
sources.append(("commodity-mango-pulp", root / "mango-pulp-fresh.png"))
for name, source in sources:
    with Image.open(source) as image:
        thumbnail = ImageOps.contain(image.convert("RGB"), (384, 384))
        thumbnail.save(out / (name + ".webp"), "WEBP", quality=78, method=6)
print(f"Built {len(sources)} catalog thumbnails")
