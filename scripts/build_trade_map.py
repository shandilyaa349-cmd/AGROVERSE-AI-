"""Build a simplified equirectangular SVG map from Natural Earth 110m GeoJSON.

Usage: python scripts/build_trade_map.py path/to/ne_110m_admin_0_countries.geojson
Source: https://www.naturalearthdata.com/downloads/110m-cultural-vectors/110m-admin-0-countries/
Natural Earth data is public domain.
"""
import json
import sys
from pathlib import Path

source = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
features = []
for feature in source["features"]:
    props = feature["properties"]
    code = props.get("ISO_A2_EH") or props.get("ISO_A2")
    if not code or len(code) != 2 or code == "-99" or props.get("ADMIN") == "Antarctica":
        continue
    geometry = feature["geometry"]
    polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    paths = []
    for polygon in polygons:
        ring = polygon[0]
        # Split at the antimeridian to avoid a line across the entire map.
        segments = [[]]
        for lon, lat, *_ in ring:
            if segments[-1] and abs(lon - segments[-1][-1][0]) > 180:
                segments.append([])
            segments[-1].append((lon, lat))
        for segment in segments:
            if len(segment) < 3:
                continue
            pts = [((lon + 180) * 2, (90 - lat) * 2) for lon, lat in segment]
            paths.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z")
    if paths:
        features.append({"code": code, "name": props.get("ADMIN"), "path": "".join(paths),
                         "x": round((props.get("LABEL_X", 0) + 180) * 2, 1),
                         "y": round((90 - props.get("LABEL_Y", 0)) * 2, 1)})
target = Path(__file__).resolve().parents[1] / "frontend/src/lib/trade-map.json"
target.write_text(json.dumps(features, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")

