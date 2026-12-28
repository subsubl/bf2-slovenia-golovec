#!/usr/bin/env python3
"""
Compile Slovenia Golovec V2 (True 1:1 Scale, 2 km x 2 km River-Centred):
- 1:1 metric scale: 1 BF2 meter == 1 real-world meter (2048 m x 2048 m)
- Native 2m ARSO/GURS LiDAR DEM (1025x1025 cropped from Heightmap.raw)
- True OSM road widths with asphalt/dirt detailmaps, lane markings & vehicle physics
- 3 Ljubljanica river bridges sized for true 1:1 river spans (40-45 m)
- GURS nDMP building classification, 3-zone forest overgrowth & 9k+ tree collisions
- 3D spatial audio, interactive bird flocks, tactical minimap & Info/ menu graphics
"""
import glob
import math
import os
import re
import shutil
import struct
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict

import numpy as np
import pyproj
from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt, gaussian_filter, gaussian_filter1d

WORKSPACE_DIR = "/home/ator/BF2"
V1_LEVEL_DIR = "/media/ator/Tera/Bf2/Battlefield 2/mods/bf2/Levels/slovenia_golovec"
LEVEL_NAME = "slovenia_golovec_v2"
LEVEL_DIR = f"/media/ator/Tera/Bf2/Battlefield 2/mods/bf2/Levels/{LEVEL_NAME}"
RAW_DIR = os.path.join(LEVEL_DIR, "_raw_files")
DV_DIR = "/media/ator/Tera/Bf2/Battlefield 2/mods/bf2/Levels/Dragon_Valley"

SEA_WATER_LEVEL = 269.50

# V2 2x2 km window center offset in 1:1 meters from V1 origin (468498.0, 99466.0).
# Must be even numbers so the 2m Heightmap.raw grid aligns without resampling.
V2_DX0 = 180.0
V2_DZ0 = 1000.0
ORIGIN_E_V2 = 468498.0 + V2_DX0
ORIGIN_N_V2 = 99466.0 + V2_DZ0

# Three authentic Ljubljanica river bridge crossings inside the V2 2x2 km window,
# sized to span the true 1:1 40-45 m river width:
# (name, bridge_type, cx, cz, yaw_deg, y_road, half_span_m)
LJUBLJANICA_BRIDGES = [
    ("Fuzine_Castle_Bridge", "stone_1", -232.0, 576.8, 116.0, 272.50, 9.827),
    ("Vevce_Bridge", "woodsteel_4", -97.4, 591.0, 6.8, 273.60, 20.00),
    ("Zadvor_Vevce_South_Bridge", "stone_2", 358.0, -72.0, 12.0, 272.30, 19.65),
]

# Six real-world Control Points in V2 1:1 coordinates:
CONTROL_POINTS = [
    (1, "CP_EU_BASE", 1, 20, -150.0, -680.0),
    (2, "CP_ZADVOR_SOUTH", 0, 24, 360.0, -520.0),
    (3, "CP_ZADVOR_BRIDGE", 0, 22, 340.0, -140.0),
    (4, "CP_VEVCE_MILL", 0, 22, 110.0, 440.0),
    (5, "CP_GRAD_FUZINE", 0, 22, -190.0, 545.0),
    (6, "CP_MEC_BASE", 2, 20, -120.0, 810.0),
]

STATIC_PIVOT_Y = {
    "office_building": 2.25,
    "constructhouse_01": 6.22,
    "constructhouse_01_v2": 0.00,
    "lrgfactorybuilding": 23.03,
    "midfactorybuilding": 10.43,
    "lrgstrgbuilding_01": 13.62,
    "lrgstrgbuilding_02": 4.76,
    "lrgstrgbuilding_03": 7.58,
    "lrgstrgbuilding_04": 5.06,
    "ch_house_modern_01": 2.92,
    "ch_house_modern_01_v2": 3.25,
    "ch_house_modern_02": 5.89,
    "ch_house_modern_02_v2": 5.46,
    "ch_house_modern_03": 5.09,
    "ch_house_01": 4.21,
    "ch_house_02": 4.28,
    "ch_house_02_v2": 4.32,
    "ch_house_05": 2.83,
    "ch_house_05_v2": 2.85,
    "ch_house_05_v3": 2.84,
    "ch_farm_01": 2.43,
    "ch_farm_01_v2": 2.42,
    "ch_farm_01_v3": 1.25,
    "ch_farm_02": 0.14,
    "ch_farm_03": 3.36,
    "ch_farm_03_v2": 3.93,
    "ch_farm_03_v3": 3.30,
    "ch_farm_03_v4": 0.54,
    "storage_shed": 3.63,
    "gatehouse": 1.69,
    "toolshed": 2.06,
    "ch_boathouse_01": 4.45,
    "chpowerstation": 10.01,
    "chimney_02": 50.87,
    "silo_02": 20.52,
    "mi_antenna": 16.72,
    "antennamast": 17.53,
    "cablepole": 4.60,
    "lamp_post": 2.76,
    "lamppost_highway_01": 2.80,
    "stonefence_10m": 0.50,
    "wirefence_24m": 1.25,
    "oilscistern_01": 3.50,
    "fueltank_01": 2.50,
    "brickwall": 1.20,
    "rock10m": 0.0,
    "rock5m": 0.0,
    "rock2m": 0.0,
    "dock_straight_10m": 0.0,
    "dock_ramp": 0.0,
}

# Authentic Vevce Paper Mill (Papirnica Vevce) industrial halls, clarifier tanks & Grad Fuzine walls
LANDMARK_HALLS = [
    ("lrgfactorybuilding", -218.0, 385.0, 0.3),
    ("lrgstrgbuilding_01", -218.0, 290.0, 0.3),
    ("lrgfactorybuilding", -218.0, 200.0, 0.3),
    ("lrgstrgbuilding_02", -144.0, 345.0, 0.4),
    ("lrgstrgbuilding_03", -146.0, 433.0, 0.6),
    ("midfactorybuilding", -110.0, 408.0, 0.4),
    ("lrgstrgbuilding_04", -85.5, 370.0, 0.7),
    ("oilscistern_01", -323.7, 308.0, 0.0),
    ("fueltank_01", -322.0, 282.6, 0.0),
    ("lrgstrgbuilding_02", 141.0, 520.3, 90.9),
    ("lrgstrgbuilding_04", 131.5, 407.8, 89.2),
    ("brickwall", -295.0, 610.0, 128.5),
    ("brickwall", -272.0, 567.0, 39.7),
]

# Riverbank karst boulders, MHE Fuzine weir rapids & wooden boat launch docks
# (template, x, y_override_or_None, z, yaw_deg)
SHORELINE_PROPS = [
    # Boat 1 Dock (CP_GRAD_FUZINE boat at (-232, 515))
    ("dock_straight_10m", -219.0, 270.10, 515.0, 90.0),
    ("dock_ramp", -213.5, 271.20, 515.0, 90.0),
    # Boat 2 Dock (CP_ZADVOR_BRIDGE boat at (358, -72))
    ("dock_straight_10m", 355.0, 270.10, -87.0, 32.0),
    ("dock_ramp", 348.0, 271.10, -92.0, 32.0),
    # MHE Fuzine Weir Karst Rapids Boulders (half-submerged at y=269.40)
    ("rock10m", -258.0, 269.40, 535.0, 25.0),
    ("rock5m", -248.0, 269.40, 538.0, 75.0),
    ("rock5m", -236.0, 269.40, 546.0, 140.0),
    ("rock10m", -226.0, 269.40, 558.0, 200.0),
    ("rock5m", -270.0, 269.40, 545.0, 10.0),
    ("rock2m", -222.0, 269.40, 566.0, 50.0),
    # Riverbank boulders along Vevce & Zadvor bends
    ("rock5m", -60.0, None, 570.0, 30.0),
    ("rock5m", 55.0, None, 415.0, 110.0),
    ("rock5m", 250.0, None, 110.0, 65.0),
    ("rock5m", 460.0, None, -110.0, 150.0),
]


def bootstrap_v2_dir():
    """Ensure slovenia_golovec_v2 directory structure exists with V1 template files."""
    if not os.path.isdir(RAW_DIR):
        os.makedirs(LEVEL_DIR, exist_ok=True)
        shutil.copytree(os.path.join(V1_LEVEL_DIR, "_raw_files"), RAW_DIR)
        shutil.copytree(os.path.join(V1_LEVEL_DIR, "Info"), os.path.join(LEVEL_DIR, "Info"))
        for zn in ["client.zip", "server.zip"]:
            shutil.copy2(os.path.join(V1_LEVEL_DIR, zn), os.path.join(LEVEL_DIR, zn))

    # Update level name references inside .con / .tai / .desc files
    for rel in [
        "Init.con",
        "init.con",
        "Terrain.con",
        "Overgrowth/Overgrowth.con",
        "OvergrowthSystem.con",
        "Overgrowth/OvergrowthAtlas.tai",
        "UndergrowthAtlas.tai",
    ]:
        fp = os.path.join(RAW_DIR, rel)
        if os.path.isfile(fp):
            with open(fp, "r", errors="ignore") as f:
                txt = f.read()
            txt = (
                txt.replace("slovenia_golovec_v2", "slovenia_golovec")
                .replace("slovenia_golovec", LEVEL_NAME)
            )
            with open(fp, "w") as f:
                f.write(txt)

    old_desc = os.path.join(LEVEL_DIR, "Info", "slovenia_golovec.desc")
    new_desc = os.path.join(LEVEL_DIR, "Info", f"{LEVEL_NAME}.desc")
    if os.path.isfile(old_desc) and not os.path.isfile(new_desc):
        shutil.move(old_desc, new_desc)
    if os.path.isfile(new_desc):
        desc_txt = """<map>
\t<name> Slovenia Golovec V2 (1:1 2km) </name>
\t<briefing> True 1:1 scale 2km x 2km battlefield along the Ljubljanica river in SE Ljubljana (Fuzine Castle, Vevce, Zadvor, lower Golovec). Real GURS 2m LiDAR and true-width OpenStreetMap roads. </briefing>
\t<music> common/sound/menu/music/load_MEC_music.ogg </music>
\t<modes>
\t\t<mode type="gpm_cq">
\t\t\t<maptype players="16" type="headon">Head-On Conquest along the Ljubljanica</maptype>
\t\t\t<maptype players="32" type="headon">Head-On Conquest along the Ljubljanica</maptype>
\t\t\t<maptype players="64" type="headon">Head-On Conquest along the Ljubljanica</maptype>
\t\t</mode>
\t\t<mode type="gpm_coop">
\t\t\t<maptype players="16" type="headon">Co-Op Conquest along the Ljubljanica</maptype>
\t\t\t<maptype players="32" type="headon">Co-Op Conquest along the Ljubljanica</maptype>
\t\t\t<maptype players="64" type="headon">Co-Op Conquest along the Ljubljanica</maptype>
\t\t</mode>
\t\t<mode type="sp1">
\t\t\t<maptype players="16" type="headon">Singleplayer Conquest along the Ljubljanica</maptype>
\t\t\t<maptype players="32" type="headon">Singleplayer Conquest along the Ljubljanica</maptype>
\t\t\t<maptype players="64" type="headon">Singleplayer Conquest along the Ljubljanica</maptype>
\t\t</mode>
\t</modes>
</map>
"""
        with open(new_desc, "w") as f:
            f.write(desc_txt)


def extract_osm_and_raba_layers_v2():
    """
    Parse cached OSM XML + RABA-KGZ polygons projected at TRUE 1:1 scale
    onto the 2048 m x 2048 m V2 window centered at (ORIGIN_E_V2, ORIGIN_N_V2).
    Returns:
      - river_mask_1025 (1025x1025 bool, 2 m/px, South-up, matches HeightmapPrimary)
      - river_mask_2048 (2048x2048 bool, 1 m/px, South-up)
      - road_mask_2048 (2048x2048 uint8, 1 m/px, South-up: 2=paved, 1=track/path)
      - markings_4096 (4096x4096 uint8, 0.5 m/px, South-up: 1=centre dash, 2=edge line)
      - meadow_mask_2048 (2048x2048 bool, 1 m/px, South-up)
      - infra_props: list of (template_name, wx, wz, yaw_deg) in 1:1 V2 world meters
    """
    to_d96 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:3794", always_xy=True)

    nodes = {}
    ways = {}
    relations = []
    power_towers = {}
    power_poles = {}
    street_lamps = {}

    for path in sorted(glob.glob(os.path.join(WORKSPACE_DIR, ".osm_cache", "osm_*.xml"))):
        tree = ET.parse(path)
        root = tree.getroot()
        for nd in root.findall("node"):
            nid = nd.attrib["id"]
            if nid in nodes:
                continue
            lat = float(nd.attrib["lat"])
            lon = float(nd.attrib["lon"])
            e, n = to_d96.transform(lon, lat)
            # True 1:1 world meters relative to V2 center
            wx = e - ORIGIN_E_V2
            wz = n - ORIGIN_N_V2
            # 1 m/px grid on [0, 2048]
            gx = wx + 1024.0
            gz = wz + 1024.0
            nodes[nid] = (gx, gz, wx, wz)

            tags = {t.attrib["k"]: t.attrib["v"] for t in nd.findall("tag")}
            if tags and abs(wx) <= 990.0 and abs(wz) <= 990.0:
                if tags.get("power") == "tower":
                    power_towers[nid] = (wx, wz)
                elif tags.get("power") == "pole":
                    power_poles[nid] = (wx, wz)
                elif tags.get("highway") == "street_lamp":
                    street_lamps[nid] = (wx, wz)

        for way in root.findall("way"):
            wid = way.attrib["id"]
            if wid in ways:
                continue
            tags = {t.attrib["k"]: t.attrib["v"] for t in way.findall("tag")}
            nds = [nd.attrib["ref"] for nd in way.findall("nd") if nd.attrib["ref"] in nodes]
            if nds:
                ways[wid] = (tags, nds, [(nodes[r][0], nodes[r][1]) for r in nds])

        for rel in root.findall("relation"):
            tags = {t.attrib["k"]: t.attrib["v"] for t in rel.findall("tag")}
            members = [
                (m.attrib["type"], m.attrib["ref"], m.attrib.get("role", ""))
                for m in rel.findall("member")
            ]
            relations.append((tags, members))

    # 1. Reconstruct Ljubljanica river mask at 1 m/px (2048x2048) & 2 m/px (1025x1025)
    rel_members = next(m for t, m in relations if t.get("water") == "river")
    outer_ways = [
        (ref, ways[ref][1], ways[ref][2])
        for t, ref, role in rel_members
        if ref in ways and role == "outer"
    ]
    inner_ways = [
        (ref, ways[ref][1], ways[ref][2])
        for t, ref, role in rel_members
        if ref in ways and role == "inner"
    ]

    segs = [list(pts) for _, _, pts in outer_ways]
    chain = segs.pop(0)
    while segs:
        best_i, best_rev, best_d = 0, False, 1e18
        for i, s in enumerate(segs):
            d0 = (s[0][0] - chain[-1][0]) ** 2 + (s[0][1] - chain[-1][1]) ** 2
            d1 = (s[-1][0] - chain[-1][0]) ** 2 + (s[-1][1] - chain[-1][1]) ** 2
            if d0 < best_d:
                best_i, best_rev, best_d = i, False, d0
            if d1 < best_d:
                best_i, best_rev, best_d = i, True, d1
        s = segs.pop(best_i)
        if best_rev:
            s = list(reversed(s))
        chain.extend(s[1:] if best_d < 1.0 else s)

    river_img_2048 = Image.new("L", (2048, 2048), 0)
    r_draw = ImageDraw.Draw(river_img_2048)
    r_draw.polygon(chain, fill=1)
    for _, _, ipts in inner_ways:
        if len(ipts) >= 3:
            r_draw.polygon(ipts, fill=0)
    if "538835423" in ways:
        r_draw.line(ways["538835423"][2], fill=1, width=10)
    river_mask_2048 = np.array(river_img_2048, dtype=bool)

    river_img_1025 = Image.new("L", (1025, 1025), 0)
    r1_draw = ImageDraw.Draw(river_img_1025)
    r1_draw.polygon([(x * 0.5, z * 0.5) for x, z in chain], fill=1)
    for _, _, ipts in inner_ways:
        if len(ipts) >= 3:
            r1_draw.polygon([(x * 0.5, z * 0.5) for x, z in ipts], fill=0)
    if "538835423" in ways:
        r1_draw.line([(x * 0.5, z * 0.5) for x, z in ways["538835423"][2]], fill=1, width=5)
    river_mask_1025 = np.array(river_img_1025, dtype=bool)

    # 2. Rasterize RABA-KGZ Meadows & True-Width OSM Roads (1 m/px on 2048x2048 and 0.5 m/px on 4096x4096)
    meadow_img = Image.new("L", (2048, 2048), 0)
    m_draw = ImageDraw.Draw(meadow_img)
    road_img_2048 = Image.new("L", (2048, 2048), 0)
    rd_draw_2048 = ImageDraw.Draw(road_img_2048)
    road_img_4096 = Image.new("L", (4096, 4096), 0)
    rd_draw_4096 = ImageDraw.Draw(road_img_4096)
    mk_img = Image.new("L", (4096, 4096), 0)
    mk_draw = ImageDraw.Draw(mk_img)

    # True OSM physical widths in meters:
    true_widths_m = {
        "motorway": 10,
        "motorway_link": 7,
        "trunk": 9,
        "primary": 8,
        "secondary": 7,
        "tertiary": 6,
        "residential": 5,
        "unclassified": 5,
        "living_street": 4,
        "service": 3,
        "track": 3,
        "path": 2,
        "footway": 2,
        "cycleway": 2,
    }

    fence_ways = []
    main_road_ways = []

    for wid, (tags, nds, pts) in ways.items():
        lu = tags.get("landuse", "")
        raba = tags.get("raba:id", "")
        if (
            lu in ("farmland", "meadow", "grass", "orchard", "pasture")
            or raba in ("1100", "1300", "1222", "1221")
        ) and len(pts) >= 3:
            m_draw.polygon(pts, fill=1)

        hw = tags.get("highway", "")
        rw = tags.get("railway", "")
        pts_4k = [(x * 2.0, z * 2.0) for x, z in pts]

        if hw in ("motorway", "motorway_link", "trunk", "primary", "secondary", "tertiary"):
            wm = true_widths_m[hw]
            rd_draw_2048.line(pts, fill=2, width=wm)
            rd_draw_4096.line(pts_4k, fill=2, width=wm * 2)
            if hw in ("motorway", "primary", "secondary", "tertiary"):
                main_road_ways.append((hw, pts))
            # Dashed centre line (4 m dash, 5 m gap at 2 px/m -> 8 px on, 10 px off)
            carry = 0.0
            for i in range(len(pts_4k) - 1):
                (x0, z0), (x1, z1) = pts_4k[i], pts_4k[i + 1]
                L = math.hypot(x1 - x0, z1 - z0)
                if L < 1e-6:
                    continue
                ux_, uz_ = (x1 - x0) / L, (z1 - z0) / L
                t = -carry
                while t < L:
                    a, b = max(t, 0.0), min(t + 8.0, L)
                    if b > a:
                        mk_draw.line([(x0 + ux_ * a, z0 + uz_ * a), (x0 + ux_ * b, z0 + uz_ * b)], fill=1, width=1)
                    t += 18.0
                carry = (carry + L) % 18.0
        elif hw in ("residential", "unclassified", "service", "living_street"):
            wm = true_widths_m[hw]
            rd_draw_2048.line(pts, fill=2, width=wm)
            rd_draw_4096.line(pts_4k, fill=2, width=wm * 2)
        elif hw in ("track", "path", "footway", "cycleway") or rw == "rail":
            wm = true_widths_m.get(hw, 2)
            rd_draw_2048.line(pts, fill=1, width=wm)
            rd_draw_4096.line(pts_4k, fill=1, width=wm * 2)

        if tags.get("barrier") in ("fence", "wall") and len(pts) >= 2:
            fence_ways.append((tags.get("barrier"), pts))

    meadow_mask_2048 = np.array(meadow_img, dtype=bool)
    road_mask_2048 = np.array(road_img_2048, dtype=np.uint8)
    road_mask_4096 = np.array(road_img_4096, dtype=np.uint8)
    markings_4096 = np.array(mk_img, dtype=np.uint8)

    # 3. Curated OSM Infrastructure & Landmarks in V2 1:1 coordinates
    infra_props = []
    placed_xy = []

    def can_place_prop(x: float, z: float, min_dist: float) -> bool:
        if abs(x) > 980.0 or abs(z) > 980.0:
            return False
        for px, pz in placed_xy:
            if (x - px) ** 2 + (z - pz) ** 2 < min_dist * min_dist:
                return False
        return True

    # MHE Fuzine Hydroelectric Weir & Powerhouse (V1 1:1 (-104, 1564) -> V2 (-284, 564))
    infra_props.append(("chpowerstation", -284.0, 564.0, 20.0))
    infra_props.append(("dam_ironbridge_part2", -264.0, 542.0, 69.6))
    infra_props.append(("dam_ironbridge_part2", -230.0, 554.0, 69.6))
    # Grad Fuzine Castle Courtyard Walls
    infra_props.append(("stonefence_10m", -264.0, 608.0, 26.0))
    infra_props.append(("stonefence_10m", -246.0, 617.0, 26.0))
    infra_props.append(("stonefence_10m", -237.0, 599.0, 116.0))
    # Vevce Paper Mill industrial smokestack & silos (V1 1:1 (290, 1490) -> V2 (110, 490))
    infra_props.append(("chimney_02", 110.0, 490.0, 0.0))
    infra_props.append(("silo_02", 150.0, 476.0, 35.0))

    for _, px, pz, _ in infra_props:
        placed_xy.append((px, pz))

    for wx, wz in power_towers.values():
        if can_place_prop(wx, wz, 55.0):
            infra_props.append(("antennamast", wx, wz, 0.0))
            placed_xy.append((wx, wz))

    pole_cnt = 0
    for wx, wz in power_poles.values():
        if pole_cnt >= 45:
            break
        if can_place_prop(wx, wz, 60.0):
            infra_props.append(("cablepole", wx, wz, 0.0))
            placed_xy.append((wx, wz))
            pole_cnt += 1

    lamp_cnt = 0
    for wx, wz in street_lamps.values():
        if lamp_cnt >= 35:
            break
        if can_place_prop(wx, wz, 45.0):
            infra_props.append(("lamp_post", wx, wz, 0.0))
            placed_xy.append((wx, wz))
            lamp_cnt += 1

    for hw, pts in main_road_ways:
        if lamp_cnt >= 60:
            break
        for i in range(len(pts) - 1):
            wx0, wz0 = pts[i][0] - 1024.0, pts[i][1] - 1024.0
            wx1, wz1 = pts[i + 1][0] - 1024.0, pts[i + 1][1] - 1024.0
            if math.hypot(wx1 - wx0, wz1 - wz0) < 12.0:
                continue
            yaw = math.degrees(math.atan2(wx1 - wx0, wz1 - wz0)) % 360.0
            if can_place_prop(wx0, wz0, 75.0):
                infra_props.append(("lamp_post", wx0, wz0, yaw))
                placed_xy.append((wx0, wz0))
                lamp_cnt += 1
                if lamp_cnt >= 60:
                    break

    fence_cnt = 0
    for btype, pts in fence_ways:
        if fence_cnt >= 45:
            break
        wx0, wz0 = pts[0][0] - 1024.0, pts[0][1] - 1024.0
        wx1, wz1 = pts[-1][0] - 1024.0, pts[-1][1] - 1024.0
        if math.hypot(wx1 - wx0, wz1 - wz0) < 10.0:
            continue
        yaw = math.degrees(math.atan2(wx1 - wx0, wz1 - wz0)) % 180.0
        if can_place_prop(wx0, wz0, 35.0):
            tmpl = "stonefence_10m" if btype == "wall" else "wirefence_24m"
            infra_props.append((tmpl, wx0, wz0, yaw))
            placed_xy.append((wx0, wz0))
            fence_cnt += 1

    return (
        river_mask_1025,
        river_mask_2048,
        road_mask_2048,
        road_mask_4096,
        markings_4096,
        meadow_mask_2048,
        infra_props,
    )


def encode_dxt1_blocks(img_rgb: np.ndarray) -> bytes:
    h, w, _ = img_rgb.shape
    ph, pw = max(4, h), max(4, w)
    if ph != h or pw != w:
        img_rgb = np.pad(img_rgb, ((0, ph - h), (0, pw - w), (0, 0)), mode="edge")
    blocks = (
        img_rgb.reshape(ph // 4, 4, pw // 4, 4, 3)
        .transpose(0, 2, 1, 3, 4)
        .reshape(-1, 16, 3)
        .astype(np.int32)
    )
    cmax = blocks.max(axis=1)
    cmin = blocks.min(axis=1)
    c0 = ((cmax[:, 0] >> 3) << 11) | ((cmax[:, 1] >> 2) << 5) | (cmax[:, 2] >> 3)
    c1 = ((cmin[:, 0] >> 3) << 11) | ((cmin[:, 1] >> 2) << 5) | (cmin[:, 2] >> 3)
    swap = c0 < c1
    c0_s = np.where(swap, c1, c0).astype(np.uint16)
    c1_s = np.where(swap, c0, c1).astype(np.uint16)
    cmax_s = np.where(swap[:, None], cmin, cmax)
    cmin_s = np.where(swap[:, None], cmax, cmin)
    p0, p1 = cmax_s, cmin_s
    p2 = (2 * p0 + p1) // 3
    p3 = (p0 + 2 * p1) // 3
    pal = np.stack([p0, p1, p2, p3], axis=1)
    diff = blocks[:, :, None, :] - pal[:, None, :, :]
    dist = (diff * diff).sum(axis=-1)
    idx = dist.argmin(axis=-1).astype(np.uint32)
    idx[c0_s == c1_s] = 0
    shifts = np.arange(0, 32, 2, dtype=np.uint32)
    packed_idx = (idx << shifts[None, :]).sum(axis=1, dtype=np.uint32)
    out = np.empty(len(c0_s), dtype=[("c0", "<u2"), ("c1", "<u2"), ("idx", "<u4")])
    out["c0"], out["c1"], out["idx"] = c0_s, c1_s, packed_idx
    return out.tobytes()


def make_dxt1_dds(
    img_rgb: np.ndarray,
    flags: int = 0x000A1007,
    mipmaps: bool = True,
    header_mips_if_no_chain: int = 0,
) -> bytes:
    h, w, _ = img_rgb.shape
    mips = []
    cur = img_rgb
    while True:
        mips.append(encode_dxt1_blocks(cur))
        if not mipmaps or (cur.shape[0] == 1 and cur.shape[1] == 1):
            break
        cur = cur.astype(np.uint16)
        cur = (
            (cur[0::2, 0::2] + cur[1::2, 0::2] + cur[0::2, 1::2] + cur[1::2, 1::2]) >> 2
        ).astype(np.uint8)
    num_mips = len(mips) if mipmaps else header_mips_if_no_chain
    caps = 0x401008 if mipmaps else 0x1000
    pitch = max(1, w // 4) * max(1, h // 4) * 8
    hdr = b"DDS " + struct.pack(
        "<7I44xII4s20xII12x",
        124,
        flags,
        h,
        w,
        pitch,
        0,
        num_mips,
        32,
        4,
        b"DXT1",
        caps,
        0,
    )
    return hdr + b"".join(mips)


def make_dxt5_dds(img_rgba: np.ndarray, flags: int = 0x00081007) -> bytes:
    h, w, _ = img_rgba.shape
    rgb_bytes = encode_dxt1_blocks(img_rgba[:, :, :3])
    rgb_u64 = np.frombuffer(rgb_bytes, dtype=np.uint64)
    a_blocks = (
        img_rgba[:, :, 3]
        .reshape(h // 4, 4, w // 4, 4)
        .transpose(0, 2, 1, 3)
        .reshape(-1, 16)
    )
    a_mean = a_blocks.mean(axis=1).round().astype(np.uint64)
    alpha_u64 = a_mean | (a_mean << 8)
    out_blocks = np.empty((len(rgb_u64), 2), dtype="<u8")
    out_blocks[:, 0] = alpha_u64
    out_blocks[:, 1] = rgb_u64
    pitch = max(1, w // 4) * max(1, h // 4) * 16
    hdr = b"DDS " + struct.pack(
        "<7I44xII4s20xII12x",
        124,
        flags,
        h,
        w,
        pitch,
        0,
        0,
        32,
        4,
        b"DXT5",
        0x1000,
        0,
    )
    return hdr + out_blocks.tobytes()


def compute_lod_delta(H: np.ndarray, step: int) -> np.ndarray:
    half = step // 2
    d = np.zeros((129, 129), dtype=np.float32)
    for r in range(0, 129, half):
        for c in range(0, 129, half):
            ro = (r % step) != 0
            co = (c % step) != 0
            if not ro and not co:
                continue
            elif not ro and co:
                d[r, c] = H[r, c] - 0.5 * (H[r, c - half] + H[r, c + half])
            elif ro and not co:
                d[r, c] = H[r, c] - 0.5 * (H[r - half, c] + H[r + half, c])
            else:
                d[r, c] = H[r, c] - 0.5 * (H[r + half, c - half] + H[r - half, c + half])
    return d


def main():
    t_start = time.time()
    print("=== 0. Bootstrapping slovenia_golovec_v2 (1:1 2x2 km) ===")
    bootstrap_v2_dir()

    print("=== 1. Extracting 1:1 OSM Roads, RABA-KGZ Landuse, Infrastructure & Ljubljanica River ===")
    (
        river_mask_1025,
        river_mask_2048,
        road_mask_2048,
        road_mask_4096,
        markings_4096,
        meadow_mask_2048,
        infra_props,
    ) = extract_osm_and_raba_layers_v2()
    print(
        f"Extracted V2 1:1 Ljubljanica ({river_mask_1025.sum()} @2m px), "
        f"roads (paved={(road_mask_2048==2).sum()}, track={(road_mask_2048==1).sum()}), "
        f"and {len(infra_props)} props"
    )

    # Slice native 2m LiDAR DEM & nDMP canopy (1025x1025) from the 2049x2049 source
    c0_grid = 1024 + int(round((V2_DX0 - 1024.0) / 2.0))
    r0_grid = 1024 + int(round((V2_DZ0 - 1024.0) / 2.0))
    hm_full = (
        np.fromfile(os.path.join(WORKSPACE_DIR, "Heightmap.raw"), dtype=np.uint16).reshape(2049, 2049)
        * 0.01
    )
    hm_orig = hm_full[r0_grid : r0_grid + 1025, c0_grid : c0_grid + 1025].copy()

    ndmp_full = np.fromfile(
        os.path.join(WORKSPACE_DIR, "levels/slovenia_golovec/Overgrowth/Overgrowth.raw"),
        dtype=np.uint8,
    ).reshape(2049, 2049)
    ndmp_1025 = ndmp_full[r0_grid : r0_grid + 1025, c0_grid : c0_grid + 1025].copy()

    # Align river valley water datum to SEA_WATER_LEVEL (269.50m) & carve 2.75m channel
    h_river_col = np.zeros(1025, dtype=np.float64)
    for x in range(1025):
        rows = np.where(river_mask_1025[:, x])[0]
        if len(rows):
            h_river_col[x] = np.percentile(hm_orig[rows, x], 30)
        else:
            h_river_col[x] = h_river_col[x - 1] if x > 0 else 272.76
    h_river_smooth = gaussian_filter1d(h_river_col, sigma=8)

    dist_outside_1025 = distance_transform_edt(~river_mask_1025) * 2.0  # meters
    dist_inside_1025 = distance_transform_edt(river_mask_1025) * 2.0    # meters

    delta_col = (SEA_WATER_LEVEL - h_river_smooth)[None, :]
    w_elev = np.clip((305.0 - hm_orig) / 20.0, 0.0, 1.0)
    hm_adj = hm_orig + delta_col * w_elev

    bank_min = SEA_WATER_LEVEL + np.clip(dist_outside_1025 * 0.20, 0.25, 0.90)
    hm_adj[~river_mask_1025] = np.maximum(hm_adj[~river_mask_1025], bank_min[~river_mask_1025])

    depth = np.clip(dist_inside_1025 * 0.35, 0.30, 2.75)
    hm_adj[river_mask_1025] = SEA_WATER_LEVEL - depth[river_mask_1025]

    # Smoothly grade dry-land approach embankments at both ends of each 1:1 bridge
    yy, xx = np.mgrid[0:1025, 0:1025]
    wx_grid = xx.astype(np.float64) * 2.0 - 1024.0
    wz_grid = yy.astype(np.float64) * 2.0 - 1024.0
    for b_name, b_type, bcx, bcz, byaw, by_road, b_half in LJUBLJANICA_BRIDGES:
        rad = math.radians(byaw)
        ux, uz = math.sin(rad), math.cos(rad)
        vx, vz = math.cos(rad), -math.sin(rad)
        dx = wx_grid - bcx
        dz = wz_grid - bcz
        along = dx * ux + dz * uz
        across = np.abs(dx * vx + dz * vz)
        for sign in (-1.0, 1.0):
            d_center = sign * (b_half + 3.0)
            dist_along = np.abs(along - d_center)
            pad_mask = (~river_mask_1025) & (dist_along <= 12.0) & (across <= 10.0)
            w_pad = (
                np.clip(1.0 - dist_along / 12.0, 0.0, 1.0)
                * np.clip(1.0 - across / 10.0, 0.0, 1.0)
            )
            target_h = by_road - 0.15
            hm_adj[pad_mask] = (
                (1.0 - w_pad[pad_mask]) * hm_adj[pad_mask] + w_pad[pad_mask] * target_h
            )

    # Pre-classify OSM buildings inside V2 1:1 window with European/modern BF2 statics & grade 8m foundation pads
    def classify_building_with_ndmp(orig_t: str, xn: float, zn: float, idx: int) -> str:
        c = int(np.clip(round((xn + 1024.0) / 2.0), 0, 1024))
        r = int(np.clip(round((zn + 1024.0) / 2.0), 0, 1024))
        v = int(ndmp_1025[max(0, r - 2) : min(1025, r + 3), max(0, c - 2) : min(1025, c + 3)].max())
        h_roof = 0.0 if v == 0 else (1.5 + (v / 255.0) * 18.5)

        if orig_t == "warehouse_01":
            ind_pool = ["lrgfactorybuilding", "midfactorybuilding", "lrgstrgbuilding_02", "lrgstrgbuilding_03", "lrgstrgbuilding_04"]
            return ind_pool[idx % len(ind_pool)]
        if h_roof >= 15.5 or orig_t in ("citybuilding_01", "eu_office_01", "me_apartment_01"):
            tall_pool = ["office_building", "constructhouse_01", "ch_house_modern_02", "ch_house_modern_03"]
            return tall_pool[idx % len(tall_pool)]
        if h_roof >= 11.2 or orig_t in ("eu_building01", "eu_building02"):
            mid_pool = ["ch_house_modern_02", "ch_house_modern_02_v2", "ch_house_modern_03", "constructhouse_01"]
            return mid_pool[idx % len(mid_pool)]
        if h_roof < 5.2 or orig_t in ("shed_01", "wooden_shed", "barn_01", "barn_02", "farmhouse"):
            shed_pool = ["storage_shed", "gatehouse", "toolshed"]
            return shed_pool[idx % len(shed_pool)]
        house_pool = [
            "ch_house_modern_01",
            "ch_house_modern_01_v2",
            "constructhouse_01_v2",
            "office_building",
        ]
        return house_pool[idx % len(house_pool)]

    with open(os.path.join(WORKSPACE_DIR, "levels/slovenia_golovec/StaticObjects.con"), "r") as f:
        src_so = f.read()

    pattern = re.compile(
        r"Object\.create\s+(\S+)\s*\n"
        r"Object\.absolutePosition\s+([-\d.]+)/([-\d.]+)/([-\d.]+)\s*\n"
        r"Object\.rotation\s+([-\d.]+/[-\d.]+/[-\d.]+)\s*\n"
        r"Object\.layer\s+(\d+)"
    )

    cp_positions = [(cx, cz) for _, _, _, _, cx, cz in CONTROL_POINTS]
    placed_buildings = []

    for idx, m in enumerate(pattern.finditer(src_so)):
        orig_t, xs, ys, zs, rot, layer = m.groups()
        # x_4k, z_4k in source StaticObjects.con are already 1:1 meters from V1 origin
        xn = float(xs) - V2_DX0
        zn = float(zs) - V2_DZ0
        if abs(xn) > 990.0 or abs(zn) > 990.0:
            continue
        if any((xn - cx) ** 2 + (zn - cz) ** 2 < 28.0**2 for cx, cz in cp_positions):
            continue
        if any(
            (xn - bcx) ** 2 + (zn - bcz) ** 2 < (b_half + 18.0) ** 2
            for _, _, bcx, bcz, _, _, b_half in LJUBLJANICA_BRIDGES
        ):
            continue
        if any(
            (xn - hx) ** 2 + (zn - hz) ** 2 < 24.0**2
            for ht, hx, hz, _ in LANDMARK_HALLS
            if ht not in ("brickwall", "oilscistern_01", "fueltank_01")
        ):
            continue
        ic = int(np.clip(round((xn + 1024.0) / 2.0), 0, 1024))
        ir = int(np.clip(round((zn + 1024.0) / 2.0), 0, 1024))
        if river_mask_1025[ir, ic] or dist_outside_1025[ir, ic] < 6.0:
            continue
        if hm_adj[ir, ic] <= SEA_WATER_LEVEL + 0.45:
            continue
        t_name = classify_building_with_ndmp(orig_t, xn, zn, idx)
        min_sep = 16.0 if t_name in ("lrgfactorybuilding", "midfactorybuilding", "office_building", "storage_shed") else 10.5
        if any((xn - bx) ** 2 + (zn - bz) ** 2 < min_sep * min_sep for _, bx, bz, _, _ in placed_buildings):
            continue
        placed_buildings.append((t_name, xn, zn, rot, layer))

        # Grade a gentle 8m foundation lot on dry land
        r0, r1 = max(0, ir - 4), min(1025, ir + 5)
        c0, c1 = max(0, ic - 4), min(1025, ic + 5)
        sub_mask = ~river_mask_1025[r0:r1, c0:c1]
        if sub_mask.any():
            h_lot = max(float(hm_adj[ir, ic]), SEA_WATER_LEVEL + 0.45)
            dy_g, dx_g = np.mgrid[r0:r1, c0:c1]
            dist_lot = np.sqrt((dy_g - ir) ** 2 + (dx_g - ic) ** 2)
            w_lot = np.clip(1.0 - dist_lot / 4.5, 0.0, 1.0) * 0.65 * sub_mask
            hm_adj[r0:r1, c0:c1] = (1.0 - w_lot) * hm_adj[r0:r1, c0:c1] + w_lot * h_lot

    hp_u16 = np.clip(np.round(hm_adj * 100.0), 0, 65535).astype(np.uint16)
    assert hp_u16.shape == (1025, 1025)
    hp_m = hp_u16.astype(np.float64) * 0.01

    print(f"Primary Heightmap range: {hp_m.min():.2f}m .. {hp_m.max():.2f}m")
    print(f"Ljubljanica submerged vertices: {(hp_m <= SEA_WATER_LEVEL).sum()} (dry <= water: {(hp_m[~river_mask_1025] <= SEA_WATER_LEVEL).sum()})")

    hp_u16.tofile(os.path.join(RAW_DIR, "HeightmapPrimary.raw"))

    # Surface normals
    dh_dx = np.zeros_like(hp_m)
    dh_dz = np.zeros_like(hp_m)
    dh_dx[:, 1:-1] = (hp_m[:, 2:] - hp_m[:, :-2]) / 4.0
    dh_dx[:, 0] = (hp_m[:, 1] - hp_m[:, 0]) / 2.0
    dh_dx[:, -1] = (hp_m[:, -1] - hp_m[:, -2]) / 2.0
    dh_dz[1:-1, :] = (hp_m[2:, :] - hp_m[:-2, :]) / 4.0
    dh_dz[0, :] = (hp_m[1, :] - hp_m[0, :]) / 2.0
    dh_dz[-1, :] = (hp_m[-1, :] - hp_m[-2, :]) / 2.0

    nx, ny, nz = -dh_dx, np.ones_like(hp_m), -dh_dz
    nlen = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx /= nlen
    ny /= nlen
    nz /= nlen

    norm_b = np.clip(np.round((nz + 1.0) * 127.5), 0, 255).astype(np.uint8)
    norm_g = np.clip(np.round(ny * 255.0), 0, 255).astype(np.uint8)
    norm_r = np.clip(np.round((nx + 1.0) * 127.5), 0, 255).astype(np.uint8)
    norm_a = np.full_like(norm_b, 255, dtype=np.uint8)
    packed_normals = np.stack([norm_b, norm_g, norm_r, norm_a], axis=-1)

    # HeightmapPrimary.mat (1025x1025 uint8) with OSM Road & River Physics
    road_1025 = np.zeros((1025, 1025), dtype=np.uint8)
    road_1025[:1024, :1024] = road_mask_2048[::2, ::2]
    mat = np.full((1025, 1025), 5, dtype=np.uint8)
    mat[ny < 0.86] = 2
    mat[road_1025 > 0] = 4
    mat[hp_m <= SEA_WATER_LEVEL + 0.5] = 12
    mat[1024, :] = 0
    mat[:, 1024] = 0
    mat.tofile(os.path.join(RAW_DIR, "HeightmapPrimary.mat"))

    sec_u8 = np.full((257, 257), 182, dtype=np.uint8)
    for sec_name in [
        "HeightmapSecondary_L1U1.raw",
        "HeightmapSecondary_U1.raw",
        "HeightmapSecondary_R1U1.raw",
        "HeightmapSecondary_L1.raw",
        "HeightmapSecondary_R1.raw",
        "HeightmapSecondary_L1D1.raw",
        "HeightmapSecondary_D1.raw",
        "HeightmapSecondary_R1D1.raw",
    ]:
        sec_u8.tofile(os.path.join(RAW_DIR, sec_name))

    print("=== 2. Updating Heightdata.con, Terrain.con & Water.con ===")
    with open(os.path.join(RAW_DIR, "Heightdata.con"), "r") as f:
        hd_txt = f.read()
    hd_txt = re.sub(
        r"heightmapcluster\.setSeaWaterLevel\s+[\d.]+",
        f"heightmapcluster.setSeaWaterLevel {SEA_WATER_LEVEL:.1f}",
        hd_txt,
    )
    with open(os.path.join(RAW_DIR, "Heightdata.con"), "w") as f:
        f.write(hd_txt)

    water_con_txt = "\r\n".join(
        [
            "rem *** Slovenia Golovec V2 - Ljubljanica Karst River Settings ***",
            "renderer.waterScroll 1/0",
            "renderer.waterAnimSpeed 45",
            "renderer.waterColor 0.04/0.14/0.09",
            "renderer.waterSpecularColor 0.72/0.76/0.70/1.6",
            "renderer.waterSpecularPower 28",
            "renderer.waterFogColor 32.00/72.00/56.00",
            "renderer.waterFogStartEndAndBase 4.00/120.00/1.00/0.50",
            "terrain.waterSunIntensity 0.85",
            "",
        ]
    )
    with open(os.path.join(RAW_DIR, "Water.con"), "w") as f:
        f.write(water_con_txt)

    print("=== 3. Compiling terraindata.raw for slovenia_golovec_v2 ===")
    with zipfile.ZipFile(os.path.join(DV_DIR, "client.zip"), "r") as zf:
        dv_td = zf.read("terraindata.raw")
        dv_tai_txt = zf.read("Lightmaps/Objects/LightmapAtlas.tai").decode("latin1")
    td_bytes = bytearray(
        dv_td.replace(b"levels/dragon_valley", f"levels/{LEVEL_NAME}".encode("ascii")).replace(
            b"Levels/Dragon_Valley", f"Levels/{LEVEL_NAME}".encode("ascii")
        )
    )
    shift = len(td_bytes) - len(dv_td)
    assert shift == 24

    struct.pack_into("<fff", td_bytes, 0x0004, 2.0, 0.01, 2.0)
    struct.pack_into("<fff", td_bytes, 0x0010, 8.0, 1.5, 8.0)
    struct.pack_into("<ff", td_bytes, 0x0020, float(hp_m.max()), float(hp_m.min()))

    patch_active_lids = {}
    pos = 782593 + shift
    for _ in range(64):
        px, pz, *_ = struct.unpack_from("<iiffffff", td_bytes, pos)
        ix, iz = px + 4, pz + 4
        H_raw = hp_u16[iz * 128 : iz * 128 + 129, ix * 128 : ix * 128 + 129].astype(np.float32)
        H_meters = H_raw * 0.01
        maxh, minh = float(H_meters.max()), float(H_meters.min())
        cx = float(px * 256.0 + 128.0)
        cy = 0.5 * (maxh + minh)
        cz = float(pz * 256.0 + 128.0)
        rad = float(np.sqrt(128.0**2 + 128.0**2 + (0.5 * (maxh - minh)) ** 2))

        struct.pack_into("<iiffffff", td_bytes, pos, px, pz, maxh, minh, cx, cy, cz, rad)
        pos += 32

        vbuf = np.frombuffer(td_bytes, dtype=np.uint8, count=16641 * 24, offset=pos).reshape(129, 129, 24)
        vbuf[:, :, 4:8] = H_raw.view(np.uint8).reshape(129, 129, 4)
        vbuf[:, :, 8:12] = compute_lod_delta(H_raw, 2).view(np.uint8).reshape(129, 129, 4)
        vbuf[:, :, 12:16] = compute_lod_delta(H_raw, 4).view(np.uint8).reshape(129, 129, 4)
        vbuf[:, :, 16:20] = 0
        vbuf[:, :, 20:24] = packed_normals[iz * 128 : iz * 128 + 129, ix * 128 : ix * 128 + 129]
        pos += 16641 * 24

        lids_here = set()
        while True:
            marker = struct.unpack_from("<i", td_bytes, pos)[0]
            pos += 4
            if marker == -1:
                break
            lid, bx, by, bz, brad, c1, c2, b4, c3 = struct.unpack_from("<iffffii4si", td_bytes, pos)
            new_lid = 1 if lid == 6 else lid
            lids_here.add(new_lid)
            struct.pack_into(
                "<iffffii4si", td_bytes, pos, new_lid, bx, cy, bz, max(float(brad), rad), c1, c2, b4, c3
            )
            pos += 36 + (c1 + c3 * 12) * 2
        patch_active_lids[(iz, ix)] = lids_here

    assert pos == 44019223 + shift

    for sp_idx in range(8):
        _, _, cx, _, cz, rad = struct.unpack_from("<ifffff", td_bytes, pos + 4 - 4)
        maxh, minh, cx, cy, cz, rad = struct.unpack_from("<ffffff", td_bytes, pos + 4)
        nv = 10693 if (sp_idx % 2 == 0) else 23107
        v_f = np.frombuffer(td_bytes, dtype=np.float32, count=nv, offset=pos + 28)
        mask = v_f > 0.0
        v_f[mask] = 182.0 + np.clip((v_f[mask] - 65.0) * 0.25, 0.0, 50.0)
        new_maxh = float(v_f.max() * 1.5)
        struct.pack_into("<ffffff", td_bytes, pos + 4, new_maxh, 0.0, cx, 0.5 * new_maxh, cz, rad)
        pos += 28 + nv * 16

    assert pos == 46182647 + shift
    assert struct.unpack_from("<i", td_bytes, pos)[0] == -1
    pos += 4
    num_qt_nodes = struct.unpack_from("<i", td_bytes, pos)[0]
    assert num_qt_nodes == 5461
    pos += 4
    for n_idx in range(num_qt_nodes):
        off = pos + n_idx * 44
        min_x, _, min_z, max_x, _, max_z = struct.unpack_from("<6f", td_bytes, off + 16)
        c0 = int(np.clip(round((min_x + 1024.0) / 2.0), 0, 1024))
        c1 = int(np.clip(round((max_x + 1024.0) / 2.0), 0, 1024))
        r0 = int(np.clip(round((min_z + 1024.0) / 2.0), 0, 1024))
        r1 = int(np.clip(round((max_z + 1024.0) / 2.0), 0, 1024))
        sub_h = hp_m[r0 : r1 + 1, c0 : c1 + 1]
        struct.pack_into(
            "<6f", td_bytes, off + 16, min_x, float(sub_h.min()), min_z, max_x, float(sub_h.max()), max_z
        )
    pos += num_qt_nodes * 44
    assert pos == len(td_bytes)

    with open(os.path.join(RAW_DIR, "terraindata.raw"), "wb") as f:
        f.write(td_bytes)
    print(f"Wrote terraindata.raw ({len(td_bytes)} bytes)")

    print("=== 4. Generating PR-Style Procedural GIS Colormaps & Full 512x512 6-Layer Detailmaps ===")
    dof025_path = os.path.join(WORKSPACE_DIR, "ColorMap_v2_DOF025.png")
    if os.path.isfile(dof025_path):
        print("  Using native GURS DOF025 orthophoto (ColorMap_v2_DOF025.png)")
        cm_ortho_su = np.flipud(np.array(Image.open(dof025_path).convert("RGB"), dtype=np.uint8))
        cm_crop = np.array(
            Image.fromarray(cm_ortho_su).resize((2048, 2048), Image.Resampling.LANCZOS),
            dtype=np.uint8,
        )
    else:
        cm_full = np.flipud(np.array(Image.open(os.path.join(WORKSPACE_DIR, "ColorMap_preview.png")).convert("RGB")))
        cm_c0 = 2048 + int(round(V2_DX0 - 1024.0))
        cm_r0 = 2048 + int(round(V2_DZ0 - 1024.0))
        cm_crop = cm_full[cm_r0 : cm_r0 + 2048, cm_c0 : cm_c0 + 2048]
        cm_ortho_su = np.array(
            Image.fromarray(cm_crop).resize((4096, 4096), Image.Resampling.BICUBIC),
            dtype=np.uint8,
        )

    # Upsample GIS masks to 4096x4096 (0.5 m/px) for 2x sharper 512x512 Detailmaps
    ny_4k = (
        np.array(
            Image.fromarray((ny[:1024, :1024] * 255.0).astype(np.uint8)).resize(
                (4096, 4096), Image.Resampling.BILINEAR
            ),
            dtype=np.float32,
        )
        / 255.0
    )
    hp_4k = np.array(
        Image.fromarray(hp_m[:1024, :1024].astype(np.float32)).resize(
            (4096, 4096), Image.Resampling.BILINEAR
        ),
        dtype=np.float32,
    )
    ndmp_4k = np.array(
        Image.fromarray(ndmp_1025[:1024, :1024]).resize((4096, 4096), Image.Resampling.BILINEAR),
        dtype=np.float32,
    )
    meadow_4k = np.kron(meadow_mask_2048, np.ones((2, 2), dtype=bool))
    riv_4096 = np.kron(river_mask_2048, np.ones((2, 2), dtype=bool))
    dist_out_4k = distance_transform_edt(~riv_4096) * 0.5  # meters

    # Multi-scale procedural ground variation (zero blurry 1 m/px roofs or tree shadows)
    rng = np.random.default_rng(42)
    n_macro = np.array(
        Image.fromarray(rng.integers(0, 256, (128, 128), dtype=np.uint8)).resize((4096, 4096), Image.Resampling.BICUBIC),
        dtype=np.float32,
    ) / 255.0 - 0.5
    n_mid = np.array(
        Image.fromarray(rng.integers(0, 256, (512, 512), dtype=np.uint8)).resize((4096, 4096), Image.Resampling.BILINEAR),
        dtype=np.float32,
    ) / 255.0 - 0.5
    n_fine = rng.uniform(-0.5, 0.5, (4096, 4096)).astype(np.float32)
    noise_4k = (0.50 * n_macro + 0.35 * n_mid + 0.15 * n_fine)[:, :, None]

    # Extract macro-scale regional hue from heavily blurred orthophoto (wipes roofs/shadows, keeps real field hues)
    cm_macro_2048 = gaussian_filter(cm_crop.astype(np.float32), sigma=(14.0, 14.0, 0.0))
    cm_macro_4k = np.array(
        Image.fromarray(np.clip(cm_macro_2048, 0, 255).astype(np.uint8)).resize((4096, 4096), Image.Resampling.BILINEAR),
        dtype=np.float32,
    )

    # Full 6-Layer Detail Weights at 4096x4096 (0.5 m/px -> 512x512 per patch):
    # Layer 1 (tx*_1.dds): R = detail_dirt03, G = detail_grass05_light, B = detail_rock06
    # Layer 2 (tx*_2.dds): R = detail_tarmac01, G = detail_cobble6, B = detail_leaf
    paved_4k = (road_mask_4096 == 2) & ~riv_4096
    track_4k = (road_mask_4096 == 1) & ~riv_4096

    # Courtyard / industrial cobble zones (Grad Fuzine & Vevce Paper Mill)
    yy2, xx2 = np.mgrid[0:2048, 0:2048]
    wx2 = xx2.astype(np.float32) - 1024.0
    wz2 = yy2.astype(np.float32) - 1024.0
    cobble_2k = (
        (((wx2 - (-249.0)) ** 2 + (wz2 - 608.0) ** 2) <= 28.0**2)
        | (((wx2 - 110.0) ** 2 + (wz2 - 490.0) ** 2) <= 55.0**2)
        | (((wx2 - (-218.0)) ** 2 + (wz2 - 310.0) ** 2) <= 75.0**2)
    )
    cobble_4k = np.kron(cobble_2k, np.ones((2, 2), dtype=bool)) & ~riv_4096 & ~paved_4k

    # Priority-aware budget: tarmac + cobble + dirt claim first, then rock + leaf, remainder = grass
    w_tarmac = paved_4k.astype(np.float32)
    w_cobble = np.where(cobble_4k, 0.85, 0.0).astype(np.float32)

    w_dirt = np.zeros((4096, 4096), dtype=np.float32)
    w_dirt[track_4k] = 0.85
    w_dirt[dist_out_4k <= 3.5] = np.maximum(w_dirt[dist_out_4k <= 3.5], 0.88)
    w_dirt[hp_4k <= SEA_WATER_LEVEL] = 0.95
    w_dirt[paved_4k] = 0.0

    w_rock = np.clip((0.92 - ny_4k) / 0.14, 0.0, 1.0)
    w_rock[meadow_4k] *= 0.20
    w_rock[paved_4k | track_4k | cobble_4k] = 0.0

    w_leaf = np.clip((ndmp_4k - 35.0) / 70.0, 0.0, 0.90)
    w_leaf[meadow_4k | paved_4k | track_4k | cobble_4k | riv_4096] = 0.0

    p1 = np.clip(w_tarmac + w_cobble + w_dirt, 0.0, 1.0)
    rem1 = 1.0 - p1
    p2_sum = w_rock + w_leaf
    scale2 = np.where(p2_sum > rem1, rem1 / np.maximum(p2_sum, 1e-6), 1.0)
    w_rock *= scale2
    w_leaf *= scale2
    w_grass = np.clip(1.0 - (w_tarmac + w_cobble + w_dirt + w_rock + w_leaf), 0.0, 1.0)

    r2 = np.round(w_tarmac * 255.0).astype(np.int32)
    g2 = np.round(w_cobble * 255.0).astype(np.int32)
    b2 = np.round(w_leaf * 255.0).astype(np.int32)
    r1 = np.round(w_dirt * 255.0).astype(np.int32)
    b1 = np.round(w_rock * 255.0).astype(np.int32)
    g1 = (255 - (r2 + g2 + b2 + r1 + b1)).clip(0, 255)

    detail1_4096 = np.stack([r1, g1, b1], axis=-1).astype(np.uint8)
    detail2_4096 = np.stack([r2, g2, b2], axis=-1).astype(np.uint8)
    b1_2k = b1[::2, ::2].astype(np.uint8)
    lowdetail_2048 = np.stack([255 - b1_2k, np.zeros((2048, 2048), dtype=np.uint8), b1_2k], axis=-1)

    # Synthesize crisp 4096x4096 PR-Style GIS Colormap from the 6 normalized ground weights
    grass_col = 0.60 * np.array([86.0, 108.0, 62.0]) + 0.40 * cm_macro_4k
    dirt_col = np.array([124.0, 108.0, 82.0])
    rock_col = np.array([116.0, 113.0, 105.0])
    leaf_col = np.array([62.0, 68.0, 44.0])
    cobble_col = np.array([114.0, 113.0, 109.0])

    cmf = (
        w_grass[:, :, None] * grass_col
        + w_dirt[:, :, None] * dirt_col
        + w_rock[:, :, None] * rock_col
        + w_leaf[:, :, None] * leaf_col
        + w_cobble[:, :, None] * cobble_col
    )
    cmf = cmf * (1.0 + 0.22 * noise_4k)

    # Paint crisp 4096px OSM roads & lane markings cleanly on top
    pv = paved_4k
    tk = track_4k
    a_pv = np.clip(gaussian_filter(pv.astype(np.float32), 0.7) * 1.6, 0, 0.98)[:, :, None]
    a_tk = np.clip(gaussian_filter(tk.astype(np.float32), 0.7) * 1.5, 0, 0.80)[:, :, None]
    cmf = cmf * (1 - a_tk) + (np.array([144.0, 122.0, 88.0]) * (1.0 + 0.16 * noise_4k)) * a_tk
    cmf = cmf * (1 - a_pv) + (np.array([66.0, 67.0, 72.0]) * (1.0 + 0.10 * noise_4k)) * a_pv
    sel_c = ((markings_4096 == 1) & pv)[:, :, None]
    cmf = np.where(sel_c, np.array([224.0, 218.0, 162.0]), cmf)
    cm_south_up = np.clip(cmf, 0, 255).astype(np.uint8)

    # PR Lightmaps + Contact Shadows
    hp_flat = np.maximum(hp_m, SEA_WATER_LEVEL)
    w_dx = np.zeros_like(hp_flat)
    w_dz = np.zeros_like(hp_flat)
    w_dx[:, 1:-1] = (hp_flat[:, 2:] - hp_flat[:, :-2]) / 4.0
    w_dz[1:-1, :] = (hp_flat[2:, :] - hp_flat[:-2, :]) / 4.0
    wnx, wny, wnz = -w_dx, np.ones_like(hp_flat), -w_dz
    wnlen = np.sqrt(wnx * wnx + wny * wny + wnz * wnz)
    wnx /= wnlen
    wny /= wnlen
    wnz /= wnlen

    lx, ly, lz = -0.45, 0.75, -0.48
    llen = math.sqrt(lx * lx + ly * ly + lz * lz)
    ndotl = np.clip((wnx * lx + wny * ly + wnz * lz) / llen, 0.0, 1.0)

    contact_atten = np.ones((1025, 1025), dtype=np.float32)
    for t_name, bx, bz, _, _ in placed_buildings:
        bc = int(np.clip(round((bx + 1024.0) / 2.0), 0, 1024))
        br = int(np.clip(round((bz + 1024.0) / 2.0), 0, 1024))
        rad_px = 5 if t_name in ("lrgfactorybuilding", "midfactorybuilding", "office_building") else 3
        contact_atten[max(0, br - rad_px) : min(1025, br + rad_px + 1), max(0, bc - rad_px) : min(1025, bc + rad_px + 1)] = 0.82
    for _, _, bcx, bcz, _, _, _ in LJUBLJANICA_BRIDGES:
        bc = int(np.clip(round((bcx + 1024.0) / 2.0), 0, 1024))
        br = int(np.clip(round((bcz + 1024.0) / 2.0), 0, 1024))
        contact_atten[max(0, br - 14) : min(1025, br + 15), max(0, bc - 14) : min(1025, bc + 15)] = 0.78

    lm_g_1025 = np.clip(np.round((55.0 + 190.0 * ndotl) * contact_atten), 0, 255).astype(np.uint8)
    lm_b_1025 = np.clip(np.round((185.0 + 45.0 * wny) * contact_atten), 0, 255).astype(np.uint8)
    lm_r_1025 = np.clip(np.round((np.clip(SEA_WATER_LEVEL - hp_m, 0.0, 3.0) / 3.0) * 255.0), 0, 255).astype(np.uint8)
    lm_1025 = np.stack([lm_r_1025, lm_g_1025, lm_b_1025], axis=-1)
    lm_4096 = np.array(Image.fromarray(lm_1025).resize((4096, 4096), Image.Resampling.BILINEAR))

    zero_256 = np.zeros((256, 256, 3), dtype=np.uint8)
    zero_dm_dds = make_dxt1_dds(zero_256, flags=0x00081007, mipmaps=False)

    for iz in range(8):
        for ix in range(8):
            r0, r1 = iz * 512, (iz + 1) * 512
            c0, c1 = ix * 512, (ix + 1) * 512
            with open(os.path.join(RAW_DIR, "Colormaps", f"tx{ix:02d}x{iz:02d}.dds"), "wb") as f:
                f.write(make_dxt1_dds(cm_south_up[r0:r1, c0:c1], flags=0x000A1007, mipmaps=True))
            with open(os.path.join(RAW_DIR, "Lightmaps", f"tx{ix:02d}x{iz:02d}.dds"), "wb") as f:
                f.write(make_dxt1_dds(lm_4096[r0:r1, c0:c1], flags=0x00021007, mipmaps=True))
            lids = patch_active_lids.get((iz, ix), {0, 1, 2})
            d1_tile = detail1_4096[r0:r1, c0:c1].astype(np.float32)  # [R=dirt(2), G=grass(1), B=rock(0)]
            d2_tile = detail2_4096[r0:r1, c0:c1].astype(np.float32)  # [R=tarmac(3), G=cobble(4), B=leaf(5)]
            if 3 not in lids:
                d1_tile[:, :, 2] += d2_tile[:, :, 0]  # tarmac -> rock06
                d2_tile[:, :, 0] = 0.0
            if 4 not in lids:
                d1_tile[:, :, 2] += d2_tile[:, :, 1]  # cobble -> rock06
                d2_tile[:, :, 1] = 0.0
            if 5 not in lids:
                d1_tile[:, :, 0] += d2_tile[:, :, 2]  # leaf -> dirt03
                d2_tile[:, :, 2] = 0.0
            if 0 not in lids:
                d1_tile[:, :, 1] += d1_tile[:, :, 2]
                d1_tile[:, :, 2] = 0.0
            if 2 not in lids:
                d1_tile[:, :, 1] += d1_tile[:, :, 0]
                d1_tile[:, :, 0] = 0.0
            if 1 not in lids:
                d1_tile[:, :, 0] += d1_tile[:, :, 1]
                d1_tile[:, :, 1] = 0.0

            tot = d1_tile.sum(axis=-1) + d2_tile.sum(axis=-1)
            zero_px = tot <= 0.0
            if zero_px.any():
                if 1 in lids:
                    d1_tile[zero_px, 1] = 255.0
                elif 2 in lids:
                    d1_tile[zero_px, 0] = 255.0
                else:
                    d1_tile[zero_px, 2] = 255.0
                tot = d1_tile.sum(axis=-1) + d2_tile.sum(axis=-1)
            scale = 255.0 / np.maximum(tot, 1.0)
            d1_u8 = np.clip(np.round(d1_tile * scale[:, :, None]), 0, 255).astype(np.uint8)
            d2_u8 = np.clip(np.round(d2_tile * scale[:, :, None]), 0, 255).astype(np.uint8)

            with open(os.path.join(RAW_DIR, "Detailmaps", f"tx{ix:02d}x{iz:02d}_1.dds"), "wb") as f:
                f.write(make_dxt1_dds(d1_u8, flags=0x00081007, mipmaps=False))
            with open(os.path.join(RAW_DIR, "Detailmaps", f"tx{ix:02d}x{iz:02d}_2.dds"), "wb") as f:
                f.write(make_dxt1_dds(d2_u8, flags=0x00081007, mipmaps=False))
            dr0, dr1 = iz * 256, (iz + 1) * 256
            dc0, dc1 = ix * 256, (ix + 1) * 256
            with open(os.path.join(RAW_DIR, "LowDetailmaps", f"tx{ix:02d}x{iz:02d}.dds"), "wb") as f:
                f.write(make_dxt1_dds(lowdetail_2048[dr0:dr1, dc0:dc1], flags=0x000A1007, mipmaps=True))
        print(f"  Generated Colormaps, Lightmaps, Detailmaps & LowDetailmaps row iz={iz}/7")

    border_coords = [(0, 0), (3, 0), (7, 0), (7, 3), (7, 7), (3, 7), (0, 7), (0, 3)]
    for s_idx, (bix, biz) in enumerate(border_coords):
        shutil.copyfile(
            os.path.join(RAW_DIR, "Colormaps", f"tx{bix:02d}x{biz:02d}.dds"),
            os.path.join(RAW_DIR, "Colormaps", f"tx_s{s_idx}.dds"),
        )

    # groundhemi.dds & SimpleShadowmap
    cm_1024_su = np.array(Image.fromarray(cm_south_up).resize((1024, 1024), Image.Resampling.BILINEAR), dtype=np.uint8)
    gh_rgba = np.dstack([cm_1024_su, lm_g_1025[:1024, :1024]])
    with open(os.path.join(RAW_DIR, "groundhemi.dds"), "wb") as f:
        f.write(make_dxt5_dds(gh_rgba, flags=0x00081007))
    ss_u8 = lm_g_1025[:1024, :1024].copy()
    ss_u8.tofile(os.path.join(RAW_DIR, "SimpleShadowmap.raw"))
    with open(os.path.join(RAW_DIR, "SimpleShadowmapio.raw"), "wb") as f:
        f.write(ss_u8.tobytes() + (b"\xff" * 28))

    # Tactical Minimap (1024x1024 North-up) + Info/ thumbnails using real orthophoto for landmark clarity
    cm_ortho_1024_nu = np.flipud(
        np.array(Image.fromarray(cm_ortho_su).resize((1024, 1024), Image.Resampling.BILINEAR), dtype=np.float32)
    )
    shade_nu = np.flipud(0.76 + 0.36 * ndotl[:1024, :1024]).astype(np.float32)[:, :, None]
    mm_rgb = np.clip(cm_ortho_1024_nu * shade_nu, 0, 255).astype(np.uint8)
    river_1024_nu = np.flipud(river_mask_1025[:1024, :1024])
    road_1024_nu = np.flipud(road_1025[:1024, :1024])
    mm_rgb[road_1024_nu == 1] = (0.50 * mm_rgb[road_1024_nu == 1] + 0.50 * np.array([185, 172, 145])).astype(np.uint8)
    mm_rgb[road_1024_nu == 2] = (0.30 * mm_rgb[road_1024_nu == 2] + 0.70 * np.array([218, 212, 195])).astype(np.uint8)
    mm_rgb[river_1024_nu] = np.array([36, 106, 92], dtype=np.uint8)

    mm_img = Image.fromarray(mm_rgb)
    mm_draw = ImageDraw.Draw(mm_img)
    for _, _, bcx, bcz, byaw, _, b_half in LJUBLJANICA_BRIDGES:
        rad = math.radians(byaw)
        ux, uz = math.sin(rad), math.cos(rad)
        x0 = (bcx - (b_half + 4.0) * ux + 1024.0) / 2.0
        z0 = 1023.0 - (bcz - (b_half + 4.0) * uz + 1024.0) / 2.0
        x1 = (bcx + (b_half + 4.0) * ux + 1024.0) / 2.0
        z1 = 1023.0 - (bcz + (b_half + 4.0) * uz + 1024.0) / 2.0
        mm_draw.line([(x0, z0), (x1, z1)], fill=(60, 55, 50), width=7)
        mm_draw.line([(x0, z0), (x1, z1)], fill=(242, 224, 168), width=4)

    mm_dds = make_dxt1_dds(np.array(mm_img, dtype=np.uint8), flags=0x00081007, mipmaps=False, header_mips_if_no_chain=1)
    with open(os.path.join(RAW_DIR, "Hud", "Minimap", "ingameMap.dds"), "wb") as f:
        f.write(mm_dds)

    info_dir = os.path.join(LEVEL_DIR, "Info")
    for gm in ["gpm_cq_16_menuMap.png", "gpm_cq_32_menuMap.png", "gpm_cq_64_menuMap.png"]:
        mm_img.save(os.path.join(info_dir, gm))
    mm_img.resize((512, 512), Image.Resampling.LANCZOS).save(os.path.join(info_dir, "loadmap.png"))
    mm_img.resize((256, 256), Image.Resampling.LANCZOS).save(os.path.join(info_dir, "favoriteMap.png"))

    print("=== 5. Configuring 3-Zone LiDAR Overgrowth, OvergrowthCollision & Shoreline Undergrowth ===")
    canopy_h_1025 = np.where(ndmp_1025 > 0, 1.5 + (ndmp_1025.astype(np.float32) / 255.0) * 18.5, 0.0)
    og_raw_1025 = np.zeros((1025, 1025), dtype=np.uint8)
    og_raw_1025[(canopy_h_1025 >= 1.5) & (canopy_h_1025 < 4.5)] = 1
    og_raw_1025[(canopy_h_1025 >= 4.5) & (canopy_h_1025 < 11.5)] = 2
    og_raw_1025[canopy_h_1025 >= 11.5] = 3
    og_raw_1025[road_1025 > 0] = 0
    og_raw_1025[hp_m <= SEA_WATER_LEVEL + 0.6] = 0
    for _, bx, bz, _, _ in placed_buildings:
        bc = int(np.clip(round((bx + 1024.0) / 2.0), 0, 1024))
        br = int(np.clip(round((bz + 1024.0) / 2.0), 0, 1024))
        og_raw_1025[max(0, br - 4) : min(1025, br + 5), max(0, bc - 4) : min(1025, bc + 5)] = 0
    og_raw_1025.tofile(os.path.join(RAW_DIR, "Overgrowth", "Overgrowth.raw"))
    np.full((1025, 1025), 255, dtype=np.uint8).tofile(os.path.join(RAW_DIR, "Overgrowth", "OvergrowthShadowmap.raw"))

    meadow_1025 = np.zeros((1025, 1025), dtype=bool)
    meadow_1025[:1024, :1024] = meadow_mask_2048[::2, ::2]
    ug_raw_1025 = np.full((1025, 1025), 15, dtype=np.uint8)
    ug_raw_1025[meadow_1025 | (og_raw_1025 == 1) | (og_raw_1025 == 2)] = 2
    ug_raw_1025[og_raw_1025 == 3] = 6
    ug_raw_1025[(~river_mask_1025) & (dist_outside_1025 <= 4.0)] = 14
    ug_raw_1025[road_1025 > 0] = 15
    ug_raw_1025[river_mask_1025] = 15
    ug_raw_1025.tofile(os.path.join(RAW_DIR, "Undergrowth.raw"))

    def sample_height(x: float, z: float) -> float:
        col = np.clip((x + 1024.0) / 2.0, 0.0, 1024.0)
        row = np.clip((z + 1024.0) / 2.0, 0.0, 1024.0)
        r0 = min(int(np.floor(row)), 1023)
        c0 = min(int(np.floor(col)), 1023)
        dr, dc = row - r0, col - c0
        return float(
            (1 - dr) * (1 - dc) * hp_m[r0, c0]
            + (1 - dr) * dc * hp_m[r0, c0 + 1]
            + dr * (1 - dc) * hp_m[r0 + 1, c0]
            + dr * dc * hp_m[r0 + 1, c0 + 1]
        )

    zone1_meshes = ["nc_medbush01", "nc_leafybush01", "nc_slybush01"]
    zone2_meshes = ["nc_birch01", "nc_oak02", "nc_birch_cluster01", "nc_medbush01"]
    zone3_meshes = ["nc_pinebig01", "nc_pine_cluster01", "nc_pine_cluster02", "nc_oak01"]
    og_col_lines = []
    og_tree_count = 0
    for pz in range(16):
        for px in range(16):
            og_col_lines.append(f"rem Patch: {px}, {pz}\r\n\r\n")
            r_start, r_end = pz * 64 + 2, (pz + 1) * 64 - 2
            c_start, c_end = px * 64 + 2, (px + 1) * 64 - 2
            for r in range(r_start, r_end, 6):
                for c in range(c_start, c_end, 6):
                    h_code = (r * 31 + c * 17) % 100
                    rj = int(np.clip(r + (h_code % 5) - 2, r_start, r_end - 1))
                    cj = int(np.clip(c + ((h_code // 5) % 5) - 2, c_start, c_end - 1))
                    z_val = int(og_raw_1025[rj, cj])
                    if z_val == 0:
                        continue
                    tx, tz = cj * 2.0 - 1024.0, rj * 2.0 - 1024.0
                    if any((tx - cx) ** 2 + (tz - cz) ** 2 < 24.0**2 for cx, cz in cp_positions):
                        continue
                    ty = sample_height(tx, tz)
                    if ty <= SEA_WATER_LEVEL + 0.6:
                        continue
                    mesh = (zone1_meshes if z_val == 1 else zone2_meshes if z_val == 2 else zone3_meshes)[h_code % 3]
                    ang = (h_code / 100.0) * 2.0 * math.pi
                    cs, sn = math.cos(ang), math.sin(ang)
                    og_col_lines.append(f"Object.create {mesh}\r\n")
                    og_col_lines.append(
                        f"Object.absoluteTransformation [{cs:.6f}/0/{-sn:.6f}/0][0/1/0/0][{sn:.6f}/0/{cs:.6f}/0][{tx:.3f}/{ty:.3f}/{tz:.3f}/1]\r\n"
                    )
                    og_col_lines.append("Object.isOvergrowth 1\r\n\r\n")
                    og_tree_count += 1
            og_col_lines.append("\r\n")
    with open(os.path.join(RAW_DIR, "Overgrowth", "OvergrowthCollision.con"), "w") as f:
        f.writelines(og_col_lines)

    print("=== 6. Grounding Buildings, 3 Full-Span Bridges, Infrastructure & Object Lightmaps ===")
    donor_groups = defaultdict(lambda: defaultdict(list))
    for line in dv_tai_txt.splitlines():
        m_tai = re.match(
            r"^levels/dragon_valley/lightmaps/objects/([^=]+)=(\d+)=([^\s]+)\s+(.+)$",
            line.strip(),
        )
        if m_tai:
            tmpl, lod, coords, rhs = m_tai.groups()
            rhs_fixed = rhs.replace("levels/dragon_valley/", f"levels/{LEVEL_NAME}/")
            donor_groups[tmpl][coords].append((lod, rhs_fixed))
    donor_list = {t: list(cdict.values()) for t, cdict in donor_groups.items()}

    tai_lines = [
        f"# mods/bf2/levels/{LEVEL_NAME}/lightmaps/objects/LightmapAtlas.tai",
        "# <filename>\t\t<atlas filename>, <atlas idx>, <woffset>, <hoffset>, <width>, <height>",
        "",
    ]
    seen_tai_keys = set()

    def register_object_lightmap(tmpl: str, x: float, y: float, z: float, idx_seed: int):
        donors = donor_list.get(tmpl)
        if not donors:
            return
        ix, iy, iz_i = int(x), int(y), int(z)
        obj_key = (tmpl, ix, iy, iz_i)
        if obj_key in seen_tai_keys:
            return
        seen_tai_keys.add(obj_key)
        for lod, rhs in donors[idx_seed % len(donors)]:
            tai_lines.append(
                f"levels/{LEVEL_NAME}/lightmaps/objects/{tmpl}={lod}={ix}={iy}={iz_i}.dds\t\t{rhs}"
            )

    so_lines = [
        "rem *** Slovenia Golovec V2 (True 1:1 2x2 km) ***",
        "if v_arg1 == BF2Editor",
        "console.allowMultipleFileLoad 0",
        "endIf",
        "",
    ]
    for idx, (t_name, xn, zn, rot, layer) in enumerate(placed_buildings):
        yn = sample_height(xn, zn) + STATIC_PIVOT_Y.get(t_name, 2.83)
        so_lines.extend(
            [
                f"Object.create {t_name}",
                f"Object.absolutePosition {xn:.3f}/{yn:.3f}/{zn:.3f}",
                f"Object.rotation {rot}",
                f"Object.layer {layer}",
                "",
            ]
        )
        register_object_lightmap(t_name, xn, yn, zn, idx)

    bridge_obj_count = 0
    so_lines.append("rem *** Ljubljanica River Bridges (True 1:1 40-45 m Spans) ***")
    for b_name, b_type, bcx, bcz, byaw, by_road, b_half in LJUBLJANICA_BRIDGES:
        rad = math.radians(byaw)
        ux, uz = math.sin(rad), math.cos(rad)
        yaw_opp = (byaw + 180.0) % 360.0
        if yaw_opp > 180.0:
            yaw_opp -= 360.0

        def add_bridge_part(tmpl: str, dist_m: float, pos_y: float, rot_yaw: float):
            nonlocal bridge_obj_count
            px, pz = bcx + dist_m * ux, bcz + dist_m * uz
            so_lines.extend(
                [
                    f"Object.create {tmpl}",
                    f"Object.absolutePosition {px:.3f}/{pos_y:.3f}/{pz:.3f}",
                    f"Object.rotation {rot_yaw:.1f}/0.0/0.0",
                    "Object.layer 1",
                    "Object.setLightSourceMask 6",
                    "",
                ]
            )
            bridge_obj_count += 1

        if b_type == "stone_1":
            seg_y = by_road - 4.67
            add_bridge_part("lrg_stonebridge_head", -9.827, seg_y, yaw_opp)
            add_bridge_part("lrg_stonebridge", 0.00, seg_y, byaw)
            add_bridge_part("lrg_stonebridge_head", 9.827, seg_y, byaw)
        elif b_type == "stone_2":
            seg_y = by_road - 4.67
            add_bridge_part("lrg_stonebridge_head", -19.65, seg_y, yaw_opp)
            add_bridge_part("lrg_stonebridge", -9.825, seg_y, byaw)
            add_bridge_part("lrg_stonebridge", 9.825, seg_y, byaw)
            add_bridge_part("lrg_stonebridge_head", 19.65, seg_y, byaw)
        elif b_type == "woodsteel_4":
            seg_y = by_road
            head_y = by_road - 4.90
            add_bridge_part("woodsteel_bridge_head", -20.00, head_y, yaw_opp)
            for d_seg in (-15.0, -5.0, 5.0, 15.0):
                add_bridge_part("woodsteel_bridge_segment", d_seg, seg_y, byaw)
            add_bridge_part("woodsteel_bridge_head", 20.00, head_y, byaw)

    infra_count = 0
    so_lines.append("rem *** Curated OSM Infrastructure & Slovenian Landmarks ***")
    for idx, (tmpl, ix, iz, iyaw) in enumerate(infra_props):
        if any((ix - cx) ** 2 + (iz - cz) ** 2 < 22.0**2 for cx, cz in cp_positions):
            continue
        iy_ground = sample_height(ix, iz)
        if tmpl != "dam_ironbridge_part2" and iy_ground <= SEA_WATER_LEVEL + 0.25:
            continue
        iy = (SEA_WATER_LEVEL + 1.80) if tmpl == "dam_ironbridge_part2" else (iy_ground + STATIC_PIVOT_Y.get(tmpl, 0.0))
        so_lines.extend(
            [
                f"Object.create {tmpl}",
                f"Object.absolutePosition {ix:.3f}/{iy:.3f}/{iz:.3f}",
                f"Object.rotation {iyaw:.1f}/0.0/0.0",
                "Object.layer 1",
                "",
            ]
        )
        register_object_lightmap(tmpl, ix, iy, iz, idx)
        infra_count += 1

    # Emit Tactical Cover & Bridgehead Fortifications around Bridges & Control Points
    cover_props = []
    # Bridgehead sandbags, concrete barriers & checkpoint booms at both ends of all 3 bridges
    for _, _, bcx, bcz, byaw, _, b_half in LJUBLJANICA_BRIDGES:
        rad = math.radians(byaw)
        ux, uz = math.sin(rad), math.cos(rad)
        vx, vz = math.cos(rad), -math.sin(rad)
        for sign in (-1.0, 1.0):
            d_end = sign * (b_half + 12.0)
            ex, ez = bcx + d_end * ux, bcz + d_end * uz
            yaw_face = byaw if sign > 0 else (byaw + 180.0) % 360.0
            cover_props.append(("concretebarrier", ex + 4.2 * vx, ez + 4.2 * vz, byaw))
            cover_props.append(("concretebarrier", ex - 4.2 * vx, ez - 4.2 * vz, byaw))
            cover_props.append(("mi_sandbags_circle_half", ex + 7.0 * vx, ez + 7.0 * vz, yaw_face))
            cover_props.append(("gate_boom", ex - 6.0 * vx, ez - 6.0 * vz, (byaw + 90.0) % 360.0))

    # Flag & base tactical cover (sandbags, crates, guard towers)
    for cp_id, cp_name, team, radius, cx, cz in CONTROL_POINTS:
        cover_props.append(("mi_sandbags_circle_half", cx + 9.0, cz + 7.0, 45.0))
        cover_props.append(("mi_sandbags_circle_half", cx - 9.0, cz - 7.0, 225.0))
        cover_props.append(("woodencrate_1m", cx + 5.0, cz - 8.0, 15.0))
        cover_props.append(("boxesonpallet_01", cx - 5.5, cz + 8.5, 70.0))
        if cp_id == 1:
            cover_props.append(("mi_guard_tower_us", cx + 24.0, cz - 14.0, 0.0))
        elif cp_id == 6:
            cover_props.append(("mi_guard_tower_mech", cx - 24.0, cz + 14.0, 180.0))
        elif cp_id == 3:
            cover_props.append(("mi_guard_tower_us", cx + 18.0, cz + 16.0, 12.0))

    so_lines.append("rem *** Vevce Paper Mill (Papirnica Vevce) & Grad Fuzine Complex ***")
    for idx, (ht, hx, hz, hyaw) in enumerate(LANDMARK_HALLS):
        hy = sample_height(hx, hz) + STATIC_PIVOT_Y.get(ht, 0.0)
        so_lines.extend(
            [
                f"Object.create {ht}",
                f"Object.absolutePosition {hx:.3f}/{hy:.3f}/{hz:.3f}",
                f"Object.rotation {hyaw:.1f}/0.0/0.0",
                "Object.layer 1",
                "",
            ]
        )
        register_object_lightmap(ht, hx, hy, hz, idx)

    so_lines.append("rem *** Riverbank Karst Boulders, Weir Rapids & Boat Launch Docks ***")
    for st, sx, sy_ovr, sz, syaw in SHORELINE_PROPS:
        sy = sy_ovr if sy_ovr is not None else (sample_height(sx, sz) - 0.30)
        so_lines.extend(
            [
                f"Object.create {st}",
                f"Object.absolutePosition {sx:.3f}/{sy:.3f}/{sz:.3f}",
                f"Object.rotation {syaw:.1f}/0.0/0.0",
                "Object.layer 1",
                "",
            ]
        )

    so_lines.append("rem *** Tactical Cover & Bridgehead Fortifications ***")
    cover_count = 0
    for tmpl, kx, kz, kyaw in cover_props:
        ky_ground = sample_height(kx, kz)
        if ky_ground <= SEA_WATER_LEVEL + 0.35:
            continue
        ky = ky_ground + STATIC_PIVOT_Y.get(tmpl, 0.5)
        so_lines.extend(
            [
                f"Object.create {tmpl}",
                f"Object.absolutePosition {kx:.3f}/{ky:.3f}/{kz:.3f}",
                f"Object.rotation {kyaw:.1f}/0.0/0.0",
                "Object.layer 1",
                "",
            ]
        )
        cover_count += 1

    with open(os.path.join(RAW_DIR, "StaticObjects.con"), "w") as f:
        f.write("\n".join(so_lines))
    with open(os.path.join(RAW_DIR, "Lightmaps", "Objects", "LightmapAtlas.tai"), "w") as f:
        f.write("\r\n".join(tai_lines) + "\r\n")
    print(f"StaticObjects.con: {len(placed_buildings)} buildings, {bridge_obj_count} bridge parts, {infra_count} props, {cover_count} cover, {og_tree_count} trees")

    print("=== 7. Generating 3D Spatial Audio & Bird Flocks (AmbientObjects.con) ===")
    ambient_emitters = [
        ("S_Golovec_Weir_Dam", "common/sound/levelambients/dragon_valley/dam_ambient_1.ogg", -250.0, 548.0, 140),
        ("S_Golovec_Weir_Gen", "common/sound/levelambients/dragon_valley/generators.ogg", -284.0, 564.0, 45),
        ("S_River_Bridge_Fuzine", "common/sound/levelambients/dragon_valley/small_river_1.ogg", -232.0, 576.8, 95),
        ("S_River_Bridge_Vevce", "common/sound/levelambients/dragon_valley/small_river_1.ogg", -97.4, 591.0, 95),
        ("S_River_Bridge_Zadvor", "common/sound/levelambients/dragon_valley/small_river_1.ogg", 358.0, -72.0, 95),
        ("S_Vevce_PaperMill", "common/sound/levelambients/dragon_valley/factory_ambient.ogg", 110.0, 490.0, 140),
        ("S_Forest_Golovec_S", "common/sound/levelambients/dragon_valley/forest_1.ogg", -200.0, -650.0, 180),
        ("S_Town_Zadvor", "common/sound/levelambients/dragon_valley/village_ambient.ogg", 380.0, -450.0, 150),
        ("S_Town_Fuzine", "common/sound/levelambients/dragon_valley/village_ambient.ogg", -350.0, 450.0, 150),
    ]
    bird_triggers = [(-220.0, -600.0), (50.0, -550.0), (-400.0, 100.0), (180.0, 220.0), (-150.0, 760.0)]

    amb_lines = ["rem *** Slovenia Golovec V2 3D Spatial Audio & Birds ***", ""]
    for idx, (bx, bz) in enumerate(bird_triggers, start=1):
        t_name, e_name = f"Trigger_birds{idx}", f"Trigger_birds{idx}_AmbientEffect_{idx}"
        amb_lines.extend(
            [
                f"ObjectTemplate.create Trigger {t_name}",
                f"ObjectTemplate.activeSafe Trigger {t_name}",
                "ObjectTemplate.isNotSaveable 1",
                "ObjectTemplate.hasMobilePhysics 0",
                f"ObjectTemplate.triggerId {idx}",
                "ObjectTemplate.radius 22",
                "ObjectTemplate.events 10",
                "ObjectTemplate.chance 0.5",
                "ObjectTemplate.minimumTimeBetweenTriggering 30",
                "",
                f"ObjectTemplate.create AmbientEffectArea {e_name}",
                f"ObjectTemplate.activeSafe AmbientEffectArea {e_name}",
                "ObjectTemplate.isNotSaveable 1",
                "ObjectTemplate.hasMobilePhysics 0",
                "ObjectTemplate.radius 2",
                f"ObjectTemplate.triggerId {idx}",
                "ObjectTemplate.numNetworkedEffects 1",
                "ObjectTemplate.projectOnHeightmap 0",
                "ObjectTemplate.linkedEffectContainer e_dAmb_bird",
                "",
            ]
        )
    amb_lines.extend(["if v_arg1 == host", ""])
    for idx, (bx, bz) in enumerate(bird_triggers, start=1):
        by = sample_height(bx, bz)
        amb_lines.extend(
            [
                f"   Object.create Trigger_birds{idx}",
                f"   Object.absolutePosition {bx:.3f}/{by:.3f}/{bz:.3f}",
                "   Object.rotation 0.000/0.000/0.000",
                "   Object.layer 1",
                "",
                f"   Object.create Trigger_birds{idx}_AmbientEffect_{idx}",
                f"   Object.absolutePosition {bx:.3f}/{by + 12.0:.3f}/{bz:.3f}",
                "   Object.rotation 0.000/0.000/0.000",
                "   Object.layer 1",
                "",
            ]
        )
    amb_lines.extend(
        [
            "endIf",
            "",
            "ObjectTemplate.create Sound S_AmbientDefault",
            "ObjectTemplate.activeSafe Sound S_AmbientDefault",
            "ObjectTemplate.lowSamples 2147483647",
            "ObjectTemplate.mediumSamples 2147483647",
            'ObjectTemplate.soundFilename "common/sound/levelambients/dragon_valley/dragon_valley_global_ambient.ogg"',
            "ObjectTemplate.loopCount 0",
            "ObjectTemplate.is3dSound 0",
            "ObjectTemplate.stopType 0",
            "ObjectTemplate.volume 0.75",
            "ObjectTemplate.pitch 1",
            "ObjectTemplate.pan 0.5",
            "ObjectTemplate.reverbLevel 0",
            "ObjectTemplate.minDistance 300000",
            "",
            "Sound.addTrigger S_AmbientDefault",
            "",
        ]
    )
    for s_name, s_file, sx, sz, s_dist in ambient_emitters:
        sy = max(sample_height(sx, sz), SEA_WATER_LEVEL) + 2.0
        amb_lines.extend(
            [
                f"ObjectTemplate.create Sound {s_name}",
                f"ObjectTemplate.activeSafe Sound {s_name}",
                "ObjectTemplate.isNotSaveable 1",
                "ObjectTemplate.lowSamples 2147483647",
                "ObjectTemplate.mediumSamples 2147483647",
                f'ObjectTemplate.soundFilename "{s_file}"',
                "ObjectTemplate.loopCount 0",
                "ObjectTemplate.is3dSound 0",
                "ObjectTemplate.stopType 0",
                "ObjectTemplate.volume 0.95",
                "ObjectTemplate.pitch 1",
                "ObjectTemplate.pan 0.5",
                "ObjectTemplate.reverbLevel 0",
                f"ObjectTemplate.position {sx:.3f}/{sy:.3f}/{sz:.3f}",
                f"ObjectTemplate.minDistance {s_dist}",
                "",
                f"Sound.addTrigger {s_name}",
                "",
            ]
        )
    with open(os.path.join(RAW_DIR, "AmbientObjects.con"), "w") as f:
        f.write("\r\n".join(amb_lines))

    print("=== 8. Generating 6-CP V2 GameplayObjects.con ===")
    gpo_lines = [
        "rem *** Slovenia Golovec V2 - 1:1 Scale 6-Landmark Conquest ***",
        "CombatAreaManager.use 1",
        "CombatAreaManager.timeAllowedOutside 10.000000",
        "",
        "CombatArea.create CombatArea_Golovec",
        "CombatArea.min 0.000000/0.000000",
        "CombatArea.max 0.000000/0.000000",
        "CombatArea.addAreaPoint -950.000/-950.000",
        "CombatArea.addAreaPoint 950.000/-950.000",
        "CombatArea.addAreaPoint 950.000/950.000",
        "CombatArea.addAreaPoint -950.000/950.000",
        "CombatArea.team 0",
        "CombatArea.vehicles 4",
        "CombatArea.layer 1",
        "CombatArea.usedByPathFinding 1",
        "",
        "if v_arg1 == host",
        "",
    ]
    cp_vehicles = {
        1: [
            ("tank", "tnk_type98", "ustnk_m1a2", 14.0, 12.0, 0.0),
            ("apc", "apc_wz551", "usapc_lav25", -14.0, 12.0, 0.0),
            ("jeep1", "jep_paratrooper", "jeep_faav", 10.0, 20.0, 0.0),
            ("heli", "chthe_z8", "usthe_uh60", -22.0, -18.0, 0.0),
            ("aa", "igla_djigit", "usaas_stinger", 22.0, -12.0, 0.0),
        ],
        2: [
            ("apc", "apc_wz551", "usapc_lav25", 14.0, 10.0, 0.0),
            ("jeep", "jep_paratrooper", "jeep_faav", -12.0, 10.0, 0.0),
            ("hmg", "hmg_m2hb", "hmg_m2hb", 8.0, -12.0, 0.0),
        ],
        3: [
            ("apc", "apc_wz551", "usapc_lav25", -14.0, 10.0, 12.0),
            ("jeep", "jep_paratrooper", "jeep_faav", 12.0, 10.0, 12.0),
            ("tow", "hj8", "tow_tow", 0.0, 16.0, 12.0),
        ],
        4: [
            ("jeep", "jep_paratrooper", "jeep_faav", -12.0, -10.0, 0.0),
            ("hmg", "hmg_m2hb", "hmg_m2hb", 12.0, 10.0, 315.0),
        ],
        5: [
            ("apc", "apc_wz551", "usapc_lav25", 14.0, -10.0, 116.0),
            ("jeep", "jep_paratrooper", "jeep_faav", -12.0, -10.0, 116.0),
            ("tow", "hj8", "tow_tow", -8.0, 14.0, 0.0),
        ],
        6: [
            ("tank", "tnk_type98", "ustnk_m1a2", -14.0, -12.0, 180.0),
            ("apc", "apc_wz551", "usapc_lav25", 14.0, -12.0, 180.0),
            ("jeep1", "jep_paratrooper", "jeep_faav", -10.0, -20.0, 180.0),
            ("heli", "chthe_z8", "usthe_uh60", 24.0, 18.0, 180.0),
            ("aa", "igla_djigit", "usaas_stinger", -22.0, 14.0, 180.0),
        ],
    }
    for cp_id, cp_name, team, radius, cx, cz in CONTROL_POINTS:
        assert sample_height(cx, cz) > SEA_WATER_LEVEL + 0.5, f"{cp_name} is underwater!"
        for suf, v1, v2, vdx, vdz, vyaw in cp_vehicles.get(cp_id, []):
            sp_name = f"{cp_name}_{suf}"
            vx, vz = cx + vdx, cz + vdz
            vy_ground = sample_height(vx, vz)
            assert vy_ground > SEA_WATER_LEVEL + 0.35, f"{sp_name} at ({vx},{vz}) is underwater ({vy_ground:.2f}m)!"
            vy = vy_ground + (0.20 if suf in ("tow", "aa", "hmg") else 1.80)
            gpo_lines.extend(
                [
                    f"ObjectTemplate.create ObjectSpawner {sp_name}",
                    f"ObjectTemplate.activeSafe ObjectSpawner {sp_name}",
                    "ObjectTemplate.isNotSaveable 1",
                    "ObjectTemplate.hasMobilePhysics 0",
                    f"ObjectTemplate.setObjectTemplate 1 {v1}",
                    f"ObjectTemplate.setObjectTemplate 2 {v2}",
                    "ObjectTemplate.minSpawnDelay 20",
                    "ObjectTemplate.maxSpawnDelay 40",
                    "",
                    f"Object.create {sp_name}",
                    f"Object.absolutePosition {vx:.3f}/{vy:.3f}/{vz:.3f}",
                    f"Object.rotation {vyaw:.1f}/0.0/0.0",
                    f"Object.setControlPointId {cp_id}",
                    "Object.layer 1",
                    "",
                ]
            )
    # River patrol boats on the Ljubljanica
    for b_idx, (cp_id, bx, bz, byaw) in enumerate([(5, -232.0, 515.0, 80.0), (3, 358.0, -72.0, 300.0)], start=1):
        sp_name = f"Ljubljanica_Boat_{b_idx}"
        gpo_lines.extend(
            [
                f"ObjectTemplate.create ObjectSpawner {sp_name}",
                f"ObjectTemplate.activeSafe ObjectSpawner {sp_name}",
                "ObjectTemplate.isNotSaveable 1",
                "ObjectTemplate.hasMobilePhysics 0",
                "ObjectTemplate.setObjectTemplate 1 boat_rib",
                "ObjectTemplate.setObjectTemplate 2 boat_rib",
                "ObjectTemplate.minSpawnDelay 20",
                "ObjectTemplate.maxSpawnDelay 40",
                "",
                f"Object.create {sp_name}",
                f"Object.absolutePosition {bx:.3f}/{SEA_WATER_LEVEL + 0.5:.3f}/{bz:.3f}",
                f"Object.rotation {byaw:.1f}/0.0/0.0",
                f"Object.setControlPointId {cp_id}",
                "Object.layer 1",
                "",
            ]
        )
    gpo_lines.extend(["endIf", ""])
    for cp_id, cp_name, team, radius, cx, cz in CONTROL_POINTS:
        cy = sample_height(cx, cz) + 0.15
        gpo_lines.extend(
            [
                f"ObjectTemplate.create ControlPoint {cp_name}",
                f"ObjectTemplate.activeSafe ControlPoint {cp_name}",
                'ObjectTemplate.modifiedByUser "BF2"',
                "ObjectTemplate.setNetworkableInfo ControlPointInfo",
                "ObjectTemplate.isNotSaveable 1",
                "ObjectTemplate.hasMobilePhysics 0",
                "ObjectTemplate.hasCollisionPhysics 1",
                "ObjectTemplate.physicsType Mesh",
                "ObjectTemplate.addTemplate flagpole",
                f"ObjectTemplate.setControlPointName {cp_name}",
                f"ObjectTemplate.radius {radius}",
                f"ObjectTemplate.team {team}",
                f"ObjectTemplate.controlPointId {cp_id}",
                "ObjectTemplate.timeToGetControl 15",
                "ObjectTemplate.timeToLoseControl 15",
                "ObjectTemplate.unableToChangeTeam 0",
                "ObjectTemplate.onlyTakeableByTeam 0",
                "",
                f"Object.create {cp_name}",
                f"Object.absolutePosition {cx:.3f}/{cy:.3f}/{cz:.3f}",
                "Object.rotation 0.000/0.000/0.000",
                "Object.layer 1",
                "",
            ]
        )
        for sp_idx, (sdx, sdz, syaw) in enumerate([(-6.0, -5.0, 0.0), (6.0, 5.0, 180.0)], start=1):
            sp_id = f"SP_{cp_name}_{sp_idx}"
            sx, sz = cx + sdx, cz + sdz
            sy_ground = sample_height(sx, sz)
            assert sy_ground > SEA_WATER_LEVEL + 0.35, f"{sp_id} at ({sx},{sz}) is underwater ({sy_ground:.2f}m)!"
            sy = sy_ground + 1.25
            gpo_lines.extend(
                [
                    f"ObjectTemplate.create SpawnPoint {sp_id}",
                    f"ObjectTemplate.activeSafe SpawnPoint {sp_id}",
                    "ObjectTemplate.isNotSaveable 1",
                    "ObjectTemplate.setSpawnPositionOffset 0/1.25/0",
                    f"ObjectTemplate.setControlPointId {cp_id}",
                    "",
                    f"Object.create {sp_id}",
                    f"Object.absolutePosition {sx:.3f}/{sy:.3f}/{sz:.3f}",
                    f"Object.rotation {syaw:.1f}/0.000/0.000",
                    "Object.layer 1",
                    "",
                ]
            )
    gpo_txt = "\n".join(gpo_lines)
    with open(os.path.join(RAW_DIR, "GameplayObjects.con"), "w") as f:
        f.write(gpo_txt)
    for gm in ("gpm_cq", "gpm_coop", "sp1"):
        for sz_p in ("16", "32", "64"):
            gm_dir = os.path.join(RAW_DIR, "GameModes", gm, sz_p)
            os.makedirs(gm_dir, exist_ok=True)
            for fn in ("GameplayObjects.con", "GamePlayObjects.con"):
                with open(os.path.join(gm_dir, fn), "w") as f:
                    f.write(gpo_txt)

    # AI StrategicAreas & Singleplayer/Co-Op AI metadata
    os.makedirs(os.path.join(RAW_DIR, "AI"), exist_ok=True)
    os.makedirs(os.path.join(RAW_DIR, "AIPathFinding"), exist_ok=True)
    sa_lines = ["rem *** Slovenia Golovec V2 Strategic Areas ***", ""]
    neighbors = {
        "CP_EU_BASE": ["CP_ZADVOR_SOUTH", "CP_GRAD_FUZINE"],
        "CP_ZADVOR_SOUTH": ["CP_EU_BASE", "CP_ZADVOR_BRIDGE"],
        "CP_ZADVOR_BRIDGE": ["CP_ZADVOR_SOUTH", "CP_VEVCE_MILL"],
        "CP_VEVCE_MILL": ["CP_ZADVOR_BRIDGE", "CP_GRAD_FUZINE", "CP_MEC_BASE"],
        "CP_GRAD_FUZINE": ["CP_EU_BASE", "CP_VEVCE_MILL", "CP_MEC_BASE"],
        "CP_MEC_BASE": ["CP_GRAD_FUZINE", "CP_VEVCE_MILL"],
    }
    for cp_id, cp_name, team, radius, cx, cz in CONTROL_POINTS:
        sa_lines.extend(
            [
                f"aiStrategicArea.create {cp_name} {cx:.1f}/{cz:.1f} {radius + 10:.1f} {team} 1",
                f"aiStrategicArea.setSide {team}",
                "aiStrategicArea.setTakeable 1",
                f"aiStrategicArea.setOrderPosition {cx:.1f}/{cz:.1f}",
                "",
            ]
        )
    for src_cp, dst_list in neighbors.items():
        for dst_cp in dst_list:
            sa_lines.append(f"aiStrategicArea.addNeighbour {src_cp} {dst_cp}")
    with open(os.path.join(RAW_DIR, "AI", "StrategicAreas.ai"), "w") as f:
        f.write("\r\n".join(sa_lines) + "\r\n")
    ai_main_txt = "\r\n".join(
        [
            "rem *** Slovenia Golovec V2 AI Configuration ***",
            "ai.use 1",
            "ai.maxBotsIncludeHumans 0",
            "ai.botSkill 0.65",
            "run StrategicAreas.ai",
            "",
        ]
    )
    with open(os.path.join(RAW_DIR, "AI", "ai.ai"), "w") as f:
        f.write(ai_main_txt)
    with open(os.path.join(RAW_DIR, "AIPathFinding", "ai.con"), "w") as f:
        f.write("rem *** AI Pathfinding Settings ***\r\naiPathfinding.activeMap 1\r\n")

    # Crisp Central European Sky & Atmospheric Fog (removes washed-out 50m haze)
    sky_txt = "\r\n".join(
        [
            "Lightmanager.init",
            "Lightmanager.skycolor 0.450000/0.620000/0.820000",
            "Lightmanager.ambientcolor 0.850000/0.870000/0.900000",
            "Lightmanager.sunColor 1.55/1.45/1.28",
            "Lightmanager.sunSpecColor 1/1/1",
            "if v_arg1 == BF2Editor",
            "LightSettings.TerrainSunColor 1.38/1.26/1.06",
            "LightSettings.TerrainSkyColor 0.42/0.58/0.82",
            "LightmapSettings.waterSunIntensity 0.85",
            "else",
            "terrain.sunColor 1.38/1.26/1.06",
            "terrain.GIColor 0.42/0.58/0.82",
            "terrain.waterSunIntensity 0.85",
            "endIf",
            "Lightmanager.staticSunColor 1.00/0.94/0.80",
            "Lightmanager.staticSpecularColor 0.90/0.90/0.94",
            "Lightmanager.staticSkyColor 0.42/0.52/0.62",
            "Lightmanager.singlePointColor 0.30/0.30/0.30",
            "Lightmanager.sunDirection -0.450000/-0.750000/-0.480000",
            "Lightmanager.enableSun 1",
            "Lightmanager.effectSunColor 1.00/1.00/1.00",
            "Lightmanager.effectShadowColor 0.85/0.88/0.92",
            "Lightmanager.defaultEffectLightAffectionFactor 1",
            "Lightmanager.hemilerpbias 0.25",
            f"hemiMapManager.setBaseHemiMap Levels/{LEVEL_NAME}/groundhemi 0.000000/0.000000/0.000000 2048.000000 500.000000",
            "Lightmanager.treeAmbientColor 0.50/0.62/0.70",
            "Lightmanager.treeSunColor 0.94/0.88/0.74",
            "Lightmanager.treeSkyColor 0.65/0.78/0.92",
            "",
            "if v_arg1 == BF2Editor",
            "else",
            "run /Common/Sky/SkyDome/skydome.con",
            "run /Common/Sky/Flare/flaresprite.con",
            "endIf",
            "",
            "Skydome.skyTemplate skydome",
            "Skydome.cloudTemplate cloudlayer",
            "Skydome.hasCloudLayer 1",
            "Skydome.hasCloudLayer2 0",
            "Skydome.scrolldirection 0.04/0.01",
            "Skydome.scrolldirection2 0.08/0.06",
            "Skydome.cloudTexture common\\textures\\cloud\\cloud11",
            "Skydome.cloudTexture2 common\\textures\\cloud\\Cloud03",
            "Skydome.skyTexture common\\textures\\sky\\dragonvalley",
            "Skydome.domeRotation 170",
            "Skydome.fadeCloudsDistances 600/800",
            "Skydome.cloudLerpFactors 0.45/0.5",
            "Skydome.flareTexture common\\textures\\sunflare\\Sunglow_32bit_Star",
            "Skydome.flareDirection -0.45/0.75/-0.48",
            "",
            "Renderer.fogColor 178.00/196.00/214.00",
            "Renderer.fogStartEndAndBase 180.00/950.00/0.40/1.00",
            "",
        ]
    )
    with open(os.path.join(RAW_DIR, "Sky.con"), "w") as f:
        f.write(sky_txt)

    cam_y = sample_height(0.0, 0.0) + 55.0
    with open(os.path.join(RAW_DIR, "Init.con"), "r") as f:
        init_txt = f.read()
    init_txt = re.sub(
        r"gameLogic\.setBeforeSpawnCamera\s+\S+\s+\S+",
        f"gameLogic.setBeforeSpawnCamera 0/{cam_y:.1f}/0 0/-12/0",
        init_txt,
    )
    init_txt = re.sub(
        r"GameLogic\.MaximumLevelViewDistance\s+\d+",
        "GameLogic.MaximumLevelViewDistance 950",
        init_txt,
    )
    with open(os.path.join(RAW_DIR, "Init.con"), "w") as f:
        f.write(init_txt)
    with open(os.path.join(RAW_DIR, "init.con"), "w") as f:
        f.write(init_txt)

    print("=== 9. Packing client.zip & server.zip and Syncing to Workspace ===")
    ws_v2_dir = os.path.join(WORKSPACE_DIR, "levels", LEVEL_NAME)
    os.makedirs(ws_v2_dir, exist_ok=True)
    for archive_name in ["client.zip", "server.zip"]:
        zip_path = os.path.join(LEVEL_DIR, archive_name)
        with zipfile.ZipFile(zip_path, "r") as zf_in:
            names = list(zf_in.namelist())
        existing_lower = {n.lower() for n in names}
        if archive_name == "client.zip":
            for iz in range(8):
                for ix in range(8):
                    for suf in ("_1.dds", "_2.dds"):
                        dname = f"Detailmaps/tx{ix:02d}x{iz:02d}{suf}"
                        if dname.lower() not in existing_lower:
                            names.append(dname)
                            existing_lower.add(dname.lower())
        else:
            extra_srv = [
                "AI/StrategicAreas.ai",
                "AI/ai.ai",
                "AIPathFinding/ai.con",
            ]
            for gm_ex in ("gpm_coop", "sp1"):
                for sz_p in ("16", "32", "64"):
                    extra_srv.append(f"GameModes/{gm_ex}/{sz_p}/GamePlayObjects.con")
                    extra_srv.append(f"GameModes/{gm_ex}/{sz_p}/GameplayObjects.con")
            for es in extra_srv:
                if es.lower() not in existing_lower:
                    names.append(es)
                    existing_lower.add(es.lower())
        tmp_zip = zip_path + ".tmp"
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf_out:
            for name in names:
                raw_file = os.path.join(RAW_DIR, name)
                if os.path.isfile(raw_file):
                    zf_out.write(raw_file, name)
        os.replace(tmp_zip, zip_path)
        shutil.copy2(zip_path, os.path.join(ws_v2_dir, archive_name))
        print(f"  Packed & synced {archive_name} ({os.path.getsize(zip_path):,} bytes)")

    ws_info = os.path.join(ws_v2_dir, "Info")
    if os.path.isdir(ws_info):
        shutil.rmtree(ws_info)
    shutil.copytree(info_dir, ws_info)
    print(f"=== V2 Compilation finished in {time.time() - t_start:.1f}s ===")


if __name__ == "__main__":
    main()
