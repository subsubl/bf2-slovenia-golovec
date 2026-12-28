#!/usr/bin/env python3
"""
Fetch native 0.25 m/px Slovenian GURS Color Orthophoto (DOF025) from the official
eProstor WMS service for the exact Slovenia Golovec V2 (2048 m x 2048 m) bounding box
in EPSG:3794 (Slovenia 1996 / Slovene National Grid).

Run this on a host with internet access (outbound network is proxy-blocked inside
some sandboxes):
    python3 scripts/fetch_gurs_dof025.py

Outputs:
    ColorMap_v2_DOF025_8k.png  (8192x8192, 0.25 m/px native GURS DOF025, North-up)
    ColorMap_v2_DOF025.png     (4096x4096, 0.50 m/px Lanczos-downsampled for BF2 V2)
"""
import io
import os
import sys
import time
import urllib.parse
import urllib.request
from PIL import Image

WORKSPACE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Exact V2 2048 m x 2048 m bounding box in EPSG:3794 centered at (468678, 100466)
MIN_E, MIN_N = 467654.0, 99442.0
MAX_E, MAX_N = 469702.0, 101490.0

WMS_URL = "https://ipi.eprostor.gov.si/wms-si-gurs-dts/wms"
WMS_LAYER = "SI.GURS.ZPDZ:DOF025"

GRID_N = 8       # 8 x 8 tiles -> 256 m per tile
TILE_PX = 1024   # 1024 px / 256 m = 0.25 m/px native DOF025


def fetch_tile(ix: int, iy: int) -> Image.Image:
    # iy = 0 is North (top row), iy = GRID_N - 1 is South (bottom row)
    tile_m = (MAX_E - MIN_E) / GRID_N
    x0 = MIN_E + ix * tile_m
    x1 = x0 + tile_m
    y1 = MAX_N - iy * tile_m
    y0 = y1 - tile_m

    params = {
        "SERVICE": "WMS",
        "VERSION": "1.1.1",
        "REQUEST": "GetMap",
        "LAYERS": WMS_LAYER,
        "STYLES": "",
        "SRS": "EPSG:3794",
        "BBOX": f"{x0:.2f},{y0:.2f},{x1:.2f},{y1:.2f}",
        "WIDTH": str(TILE_PX),
        "HEIGHT": str(TILE_PX),
        "FORMAT": "image/jpeg",
    }
    url = f"{WMS_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "BF2-SloveniaGolovec/2.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        ctype = resp.headers.get("Content-Type", "")
        data = resp.read()
        if "image" not in ctype.lower():
            raise RuntimeError(f"WMS returned non-image ({ctype}): {data[:300]!r}")
        return Image.open(io.BytesIO(data)).convert("RGB")


def main():
    full_8k = Image.new("RGB", (GRID_N * TILE_PX, GRID_N * TILE_PX))
    total = GRID_N * GRID_N
    done = 0
    print(f"Fetching {total} GURS DOF025 tiles ({MIN_E:.0f},{MIN_N:.0f} .. {MAX_E:.0f},{MAX_N:.0f})...")
    for iy in range(GRID_N):
        for ix in range(GRID_N):
            for attempt in range(3):
                try:
                    tile = fetch_tile(ix, iy)
                    full_8k.paste(tile, (ix * TILE_PX, iy * TILE_PX))
                    done += 1
                    print(f"  [{done:2d}/{total}] tile ({ix},{iy}) ok", flush=True)
                    break
                except Exception as exc:
                    if attempt == 2:
                        print(f"ERROR fetching tile ({ix},{iy}): {exc}", file=sys.stderr)
                        sys.exit(1)
                    time.sleep(1.5)

    out_8k = os.path.join(WORKSPACE_DIR, "ColorMap_v2_DOF025_8k.png")
    out_4k = os.path.join(WORKSPACE_DIR, "ColorMap_v2_DOF025.png")
    full_8k.save(out_8k)
    full_8k.resize((4096, 4096), Image.Resampling.LANCZOS).save(out_4k)
    print(f"Saved {out_8k} (8192x8192 @ 0.25 m/px) and {out_4k} (4096x4096 @ 0.50 m/px).")
    print("Next step: run `python3 scripts/compile_slovenia_golovec_v2.py` to rebuild V2 with DOF025.")


if __name__ == "__main__":
    main()
