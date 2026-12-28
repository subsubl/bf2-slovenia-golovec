#!/usr/bin/env python3
"""
Generate 100% authentic, non-snow WWII European Forgotten Hope 2 buildings directly
from real OpenStreetMap building polygons (`.osm_cache/osm_*.xml`) and 0.5m GURS
LiDAR canopy/building heights (`ndmp/nDMP_*.tif`) for the 1:1 2km x 2km Ljubljana
(Golovec / Zadvor / Papirnica Vevce / Dobrunje / Sv. Urh) battlefield.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
import glob
import hashlib
import math
import os
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image
from pyproj import Transformer
from scipy.ndimage import distance_transform_edt

ORIGIN_E_V2 = 468678.0
ORIGIN_N_V2 = 100466.0
SEA_WATER_LEVEL = 269.50


@dataclass(frozen=True)
class MeshSpec:
    name: str
    w_x: float
    d_z: float
    h_y: float
    ctr_x: float
    ctr_z: float
    y_off: float
    category: str

    @property
    def long_len(self) -> float:
        return max(self.w_x, self.d_z)

    @property
    def short_len(self) -> float:
        return min(self.w_x, self.d_z)

    @property
    def diag(self) -> float:
        return math.hypot(self.w_x, self.d_z)


# Every template below is verified non-snow and present in BOTH FH2 server & client archives.
# Dimensions and centroid offsets are parsed from exact `.collisionmesh` AABBs; `y_off` is the
# empirically measured stock-FH2 median(obj_y - terrain_y) across 13 European FH2 levels.
WW2_CATALOG: dict[str, MeshSpec] = {
    # Churches
    "eu_church1": MeshSpec("eu_church1", 30.5, 19.0, 27.9, -10.9, 3.4, 0.70, "church"),
    "horgne_church": MeshSpec("horgne_church", 9.6, 15.6, 12.9, -1.5, -0.8, -0.05, "church"),
    # Industrial / Papirnica Vevce
    "factory_001_cls": MeshSpec("factory_001_cls", 14.5, 31.8, 10.4, 0.0, -0.1, 0.15, "industrial"),
    "eu_trainstation_closed": MeshSpec("eu_trainstation_closed", 28.6, 15.0, 12.5, 0.2, -0.5, 1.45, "industrial"),
    "barn_01": MeshSpec("barn_01", 40.5, 19.9, 9.0, 0.0, 0.0, -0.12, "industrial"),
    "fh_sawmill": MeshSpec("fh_sawmill", 26.7, 19.0, 5.4, 0.0, 0.0, -0.12, "industrial"),
    "indst_chimney": MeshSpec("indst_chimney", 6.0, 7.8, 44.4, 0.0, -0.9, -0.60, "chimney"),
    "fueltank_6metersmall": MeshSpec("fueltank_6metersmall", 13.3, 13.1, 7.3, 0.0, 0.0, 0.20, "tank"),
    "oiltank_big": MeshSpec("oiltank_big", 4.7, 9.3, 3.4, 0.0, 0.0, 1.45, "tank"),
    # Large civic / apartments / manor
    "ru_govermentbuilding": MeshSpec("ru_govermentbuilding", 32.2, 13.7, 12.4, 0.0, 0.0, 0.10, "large"),
    "village_house_001": MeshSpec("village_house_001", 26.0, 15.7, 10.0, 0.1, 0.0, 0.40, "large"),
    "village_house_002": MeshSpec("village_house_002", 26.0, 15.7, 10.0, 0.1, 0.0, 0.40, "large"),
    "farmhouse_01_cls": MeshSpec("farmhouse_01_cls", 27.6, 24.8, 11.8, -3.1, -6.0, 0.40, "large"),
    "ru_aptbuilding_1a_red": MeshSpec("ru_aptbuilding_1a_red", 17.9, 17.9, 14.3, -1.0, 3.5, 0.10, "large"),
    "ru_aptbuilding_1a_green": MeshSpec("ru_aptbuilding_1a_green", 17.9, 17.9, 14.3, -1.0, 3.5, 0.10, "large"),
    "ru_aptbuilding_2a_brown": MeshSpec("ru_aptbuilding_2a_brown", 18.4, 18.4, 14.3, -2.2, 2.2, 0.10, "large"),
    # Medium village / town houses
    "village_house_005_cls": MeshSpec("village_house_005_cls", 13.3, 18.4, 7.5, 0.1, 0.0, -0.94, "house"),
    "village_house_005": MeshSpec("village_house_005", 13.3, 18.4, 7.5, 0.1, 0.0, -0.96, "house"),
    "village_house_007": MeshSpec("village_house_007", 13.2, 16.5, 10.0, 0.0, 0.1, 0.45, "house"),
    "village_house_010": MeshSpec("village_house_010", 8.6, 21.0, 8.1, 0.0, -1.2, 0.12, "house"),
    "village_house_012_open": MeshSpec("village_house_012_open", 9.3, 12.7, 9.8, 0.0, 0.0, -0.87, "house"),
    "village_house_013_cls": MeshSpec("village_house_013_cls", 9.3, 12.7, 9.8, 0.0, 0.0, -0.87, "house"),
    "village_house_015": MeshSpec("village_house_015", 14.5, 14.1, 11.9, -0.1, 0.5, 0.25, "house"),
    "cornerhouse": MeshSpec("cornerhouse", 9.3, 9.3, 13.1, 0.2, 0.2, -0.18, "house"),
    "cornerhouse02": MeshSpec("cornerhouse02", 14.7, 14.7, 12.9, 0.2, 0.2, 0.10, "large"),
    "stonne_townhall": MeshSpec("stonne_townhall", 12.3, 13.8, 12.4, 1.6, 0.1, -0.50, "large"),
    "cityhouse_001": MeshSpec("cityhouse_001", 11.5, 7.1, 15.1, 0.0, 0.0, 0.05, "house"),
    "townhouse019": MeshSpec("townhouse019", 6.7, 7.6, 16.4, 0.1, 0.1, 0.15, "house"),
    # Small village & rural houses
    "village_house_004": MeshSpec("village_house_004", 9.6, 7.8, 7.8, 0.0, 0.3, -1.18, "house"),
    "village_house_006": MeshSpec("village_house_006", 9.8, 8.0, 7.1, 0.0, 0.0, -0.20, "house"),
    "ru_village_house_01": MeshSpec("ru_village_house_01", 9.6, 7.1, 6.3, 0.0, 0.7, 0.30, "house"),
    "ru_village_house_02": MeshSpec("ru_village_house_02", 9.6, 7.2, 6.3, 0.0, 0.6, 0.32, "house"),
    "ru_village_house_03": MeshSpec("ru_village_house_03", 7.5, 12.6, 6.9, 0.4, 0.9, 0.10, "house"),
    "ru_village_house_04": MeshSpec("ru_village_house_04", 9.5, 8.1, 6.2, 0.0, -1.1, 0.32, "house"),
    "ru_village_house_04b": MeshSpec("ru_village_house_04b", 9.6, 8.0, 6.1, 0.0, -1.1, 0.32, "house"),
    "ru_village_house_05": MeshSpec("ru_village_house_05", 9.4, 12.4, 6.0, 1.0, 0.0, 0.38, "house"),
    "ru_loghouse_1": MeshSpec("ru_loghouse_1", 9.7, 7.6, 5.1, 0.0, 0.0, -0.27, "house"),
    "townhouse010": MeshSpec("townhouse010", 6.8, 8.4, 8.6, 0.0, 0.0, 0.15, "house"),
    "townhouse011": MeshSpec("townhouse011", 6.8, 8.4, 8.6, 0.0, 0.0, 0.15, "house"),
    "townhouse012": MeshSpec("townhouse012", 6.8, 8.4, 8.9, 0.0, 0.0, 0.15, "house"),
    "townhouse013": MeshSpec("townhouse013", 7.2, 9.4, 8.9, 0.0, 0.0, 0.15, "house"),
    "townhouse014": MeshSpec("townhouse014", 7.2, 9.4, 9.2, 0.1, -0.1, 0.15, "house"),
    "townhouse015": MeshSpec("townhouse015", 7.2, 9.4, 8.9, 0.2, -0.2, 0.15, "house"),
    "townhouse016": MeshSpec("townhouse016", 7.2, 9.4, 9.2, -0.1, -0.2, 0.15, "house"),
    # Barns
    "barn_02_cls": MeshSpec("barn_02_cls", 8.9, 17.2, 10.0, 0.0, 0.0, 0.15, "barn"),
    "barn_03_cls": MeshSpec("barn_03_cls", 9.4, 15.8, 10.1, 0.1, 0.1, 0.15, "barn"),
    "ru_barn_01": MeshSpec("ru_barn_01", 12.5, 21.1, 8.8, -1.0, -6.3, 0.03, "barn"),
    "ru_barn_02": MeshSpec("ru_barn_02", 6.5, 10.7, 6.0, 0.0, 0.0, 0.15, "barn"),
    "ru_barn_03": MeshSpec("ru_barn_03", 6.4, 10.4, 6.9, 0.0, 0.0, 0.15, "barn"),
    "ru_barn_04_cls": MeshSpec("ru_barn_04_cls", 7.0, 9.4, 9.1, -0.4, 0.0, -0.04, "barn"),
    "ru_barn_05": MeshSpec("ru_barn_05", 13.5, 8.3, 5.4, 0.0, 0.0, 0.05, "barn"),
    # Garages & sheds
    "open_garage": MeshSpec("open_garage", 8.5, 20.1, 7.1, 0.0, -1.9, 0.04, "shed"),
    "shed_metalroof": MeshSpec("shed_metalroof", 5.8, 10.0, 3.9, 0.1, 0.0, 0.05, "shed"),
    "woodenshed": MeshSpec("woodenshed", 3.7, 6.3, 3.8, 0.0, 0.0, 0.04, "shed"),
    "townshed001": MeshSpec("townshed001", 4.0, 4.4, 6.2, 0.1, -0.5, 0.10, "shed"),
    "townshed002": MeshSpec("townshed002", 5.5, 6.4, 7.0, 0.1, 0.1, 0.10, "shed"),
    "townshed003": MeshSpec("townshed003", 5.5, 6.4, 7.0, 0.0, 0.1, 0.10, "shed"),
    "townshed004": MeshSpec("townshed004", 3.7, 5.3, 5.6, 0.0, -0.1, 0.10, "shed"),
    "townshed005": MeshSpec("townshed005", 4.0, 4.4, 6.2, 0.0, 0.1, 0.10, "shed"),
    "townshed006": MeshSpec("townshed006", 3.6, 5.1, 5.6, 0.0, 0.0, 0.10, "shed"),
}

INDUSTRIAL_POOL = [
    WW2_CATALOG["factory_001_cls"],
    WW2_CATALOG["eu_trainstation_closed"],
    WW2_CATALOG["barn_01"],
    WW2_CATALOG["fh_sawmill"],
]
LARGE_POOL = [
    WW2_CATALOG["ru_govermentbuilding"],
    WW2_CATALOG["village_house_001"],
    WW2_CATALOG["village_house_002"],
    WW2_CATALOG["farmhouse_01_cls"],
    WW2_CATALOG["ru_aptbuilding_1a_red"],
    WW2_CATALOG["ru_aptbuilding_1a_green"],
    WW2_CATALOG["ru_aptbuilding_2a_brown"],
    WW2_CATALOG["cornerhouse02"],
    WW2_CATALOG["stonne_townhall"],
]
HOUSE_POOL = [s for s in WW2_CATALOG.values() if s.category == "house"]
BARN_POOL = [s for s in WW2_CATALOG.values() if s.category == "barn"]
SHED_POOL = [s for s in WW2_CATALOG.values() if s.category == "shed"]

# The 3 real Ljubljanica bridges inside our 2km x 2km box (cx, cz, yaw_deg, half_len_m)
BRIDGE_ZONES = [
    (-232.0, 576.8, 116.0, 28.0),   # Papirnica Vevce Mill Bridge (ironbridge 56m)
    (-97.4,  591.0,   6.8, 29.5),   # Vevce Main Bridge (5-seg woodsteel 60m)
    (358.0,  -72.0,  12.0, 29.8),   # Zadvor South Crossing (3-seg lrg_stonebridge 60m)
]


class _NdmpSampler:
    """Lazy-loading 0.5m/px GURS LiDAR nDMP building/canopy height sampler."""

    def __init__(self, ndmp_dir: str):
        self.ndmp_dir = ndmp_dir
        self._cache: dict[tuple[int, int], np.ndarray | None] = {}

    def _get_tile(self, tile_e_km: int, tile_n_km: int) -> np.ndarray | None:
        key = (tile_e_km, tile_n_km)
        if key not in self._cache:
            path = os.path.join(self.ndmp_dir, f"nDMP_{tile_e_km}_{tile_n_km}.tif")
            if os.path.isfile(path):
                arr = np.array(Image.open(path), dtype=np.float32)
                self._cache[key] = arr
            else:
                self._cache[key] = None
        return self._cache[key]

    def sample_point(self, wx: float, wz: float) -> float | None:
        e = wx + ORIGIN_E_V2
        n = wz + ORIGIN_N_V2
        te = int(math.floor(e / 1000.0))
        tn = int(math.floor(n / 1000.0))
        arr = self._get_tile(te, tn)
        if arr is None:
            return None
        col = int((e - te * 1000.0) * 2.0)
        row = int((tn * 1000.0 + 1000.0 - n) * 2.0)
        h, w = arr.shape[:2]
        if 0 <= row < h and 0 <= col < w:
            return float(arr[row, col])
        return None

    def sample_bbox_p90(self, pts: list[tuple[float, float]], default: float = 7.5) -> float:
        xs = [p[0] for p in pts]
        zs = [p[1] for p in pts]
        x0, x1 = min(xs), max(xs)
        z0, z1 = min(zs), max(zs)
        step = max(1.0, max(x1 - x0, z1 - z0) / 14.0)
        vals = []
        x = x0
        while x <= x1 + 1e-6:
            z = z0
            while z <= z1 + 1e-6:
                v = self.sample_point(x, z)
                if v is not None and v >= 2.0:
                    vals.append(v)
                z += step
            x += step
        if vals:
            return float(np.percentile(vals, 90))
        cx, cz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
        fb = []
        for dx in (-3.0, -1.5, 0.0, 1.5, 3.0):
            for dz in (-3.0, -1.5, 0.0, 1.5, 3.0):
                v = self.sample_point(cx + dx, cz + dz)
                if v is not None and v >= 2.0:
                    fb.append(v)
        return float(np.percentile(fb, 90)) if fb else default


def _polygon_area_signed(pts: list[tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x0, z0 = pts[i]
        x1, z1 = pts[(i + 1) % n]
        s += x0 * z1 - x1 * z0
    return 0.5 * s


def _polygon_centroid(pts: list[tuple[float, float]]) -> tuple[float, float]:
    # Strip duplicate closing vertex if present
    if len(pts) > 3 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-4:
        pts = pts[:-1]
    a = _polygon_area_signed(pts)
    if abs(a) < 1e-4:
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    cx = cz = 0.0
    n = len(pts)
    for i in range(n):
        x0, z0 = pts[i]
        x1, z1 = pts[(i + 1) % n]
        cross = x0 * z1 - x1 * z0
        cx += (x0 + x1) * cross
        cz += (z0 + z1) * cross
    return (cx / (6.0 * a), cz / (6.0 * a))


def _convex_hull(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    uniq = sorted(set((round(x, 3), round(z, 3)) for x, z in pts))
    if len(uniq) <= 2:
        return uniq

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in uniq:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(uniq):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _min_area_obb(pts: list[tuple[float, float]]) -> tuple[float, float, float, float, float, float, float]:
    """Return (cx, cz, long_len, short_len, ux, uz, poly_area) of minimum-area OBB."""
    area_poly = abs(_polygon_area_signed(pts))
    hull = _convex_hull(pts)
    if len(hull) < 3:
        cx, cz = _polygon_centroid(pts)
        return (cx, cz, 8.0, 6.0, 1.0, 0.0, max(area_poly, 1.0))

    best = None
    m = len(hull)
    for i in range(m):
        x0, z0 = hull[i]
        x1, z1 = hull[(i + 1) % m]
        ex, ez = x1 - x0, z1 - z0
        elen = math.hypot(ex, ez)
        if elen < 1e-6:
            continue
        ax, az = ex / elen, ez / elen
        bx, bz = -az, ax
        proj_a = [p[0] * ax + p[1] * az for p in hull]
        proj_b = [p[0] * bx + p[1] * bz for p in hull]
        min_a, max_a = min(proj_a), max(proj_a)
        min_b, max_b = min(proj_b), max(proj_b)
        len_a, len_b = max_a - min_a, max_b - min_b
        obb_area = len_a * len_b
        if best is None or obb_area < best[0]:
            ca = 0.5 * (min_a + max_a)
            cb = 0.5 * (min_b + max_b)
            cx = ca * ax + cb * bx
            cz = ca * az + cb * bz
            if len_a >= len_b:
                best = (obb_area, cx, cz, len_a, len_b, ax, az)
            else:
                best = (obb_area, cx, cz, len_b, len_a, bx, bz)

    if best is None:
        cx, cz = _polygon_centroid(pts)
        return (cx, cz, 8.0, 6.0, 1.0, 0.0, max(area_poly, 1.0))
    _, cx, cz, long_len, short_len, ux, uz = best
    return (cx, cz, long_len, short_len, ux, uz, area_poly)


def _point_in_polygon(x: float, z: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, zi = poly[i]
        xj, zj = poly[j]
        if ((zi > z) != (zj > z)) and (x < (xj - xi) * (z - zi) / (zj - zi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _point_to_segment_dist_sq(px: float, pz: float, x0: float, z0: float, x1: float, z1: float) -> float:
    dx, dz = x1 - x0, z1 - z0
    l2 = dx * dx + dz * dz
    if l2 < 1e-9:
        return (px - x0) ** 2 + (pz - z0) ** 2
    t = max(0.0, min(1.0, ((px - x0) * dx + (pz - z0) * dz) / l2))
    qx, qz = x0 + t * dx, z0 + t * dz
    return (px - qx) ** 2 + (pz - qz) ** 2


def _stable_hash_idx(way_id: str, k: int) -> int:
    digest = hashlib.sha1(way_id.encode("ascii", errors="ignore")).digest()
    return int.from_bytes(digest[:4], "little") % max(1, k)


def _compute_yaw_deg(spec: MeshSpec, ux: float, uz: float) -> float:
    """Align mesh long axis with OSM OBB long edge unit vector (ux, uz).

    BF2 Object.rotation yaw/0/0 convention:
      local +Z -> (sin(yaw), cos(yaw))
      local +X -> (cos(yaw), -sin(yaw))
    """
    ang_z = math.degrees(math.atan2(ux, uz))
    if spec.d_z >= spec.w_x:
        return ang_z % 180.0
    return (ang_z - 90.0) % 180.0


def _compensate_centroid(spec: MeshSpec, target_cx: float, target_cz: float, yaw_deg: float) -> tuple[float, float]:
    rad = math.radians(yaw_deg)
    c, s = math.cos(rad), math.sin(rad)
    pos_x = target_cx - (spec.ctr_x * c + spec.ctr_z * s)
    pos_z = target_cz - (-spec.ctr_x * s + spec.ctr_z * c)
    return pos_x, pos_z


def _compute_grounded_y(spec: MeshSpec, cx: float, cz: float, yaw_deg: float, sample_h) -> float:
    """Stock-FH2 empirical vertical placement with gentle slope sink so corners never float."""
    rad = math.radians(yaw_deg)
    c, s = math.cos(rad), math.sin(rad)
    hw = 0.45 * spec.w_x
    hd = 0.45 * spec.d_z
    h_ctr = sample_h(cx, cz)
    h_min = h_ctr
    for lx in (-hw, hw):
        for lz in (-hd, hd):
            wx = cx + lx * c + lz * s
            wz = cz - lx * s + lz * c
            h_min = min(h_min, sample_h(wx, wz))
    slope_drop = max(0.0, h_ctr - h_min)
    y_ground = h_ctr - min(0.85, max(0.0, slope_drop - 0.25))
    return y_ground + spec.y_off


def _load_osm_data(osm_cache_dir: str):
    tf = Transformer.from_crs("EPSG:4326", "EPSG:3794", always_xy=True)
    nodes: dict[str, tuple[float, float]] = {}
    seen_ways: set[str] = set()
    buildings = []
    roads = []  # (is_major, [(x0, z0), ...])

    major_hw = {"motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link", "secondary", "secondary_link", "tertiary", "tertiary_link"}
    minor_hw = {"residential", "unclassified", "living_street", "service"}

    xml_files = sorted(glob.glob(os.path.join(osm_cache_dir, "osm_*.xml")))
    if not xml_files:
        raise FileNotFoundError(f"No OSM XML files found in {osm_cache_dir}")

    for xp in xml_files:
        root = ET.parse(xp).getroot()
        for n in root.findall("node"):
            nid = n.attrib["id"]
            if nid not in nodes:
                e, nn = tf.transform(float(n.attrib["lon"]), float(n.attrib["lat"]))
                nodes[nid] = (e - ORIGIN_E_V2, nn - ORIGIN_N_V2)
        for w in root.findall("way"):
            wid = w.attrib["id"]
            if wid in seen_ways:
                continue
            tags = {t.attrib["k"]: t.attrib["v"] for t in w.findall("tag")}
            is_bldg = ("building" in tags) or (tags.get("amenity") == "place_of_worship")
            hw = tags.get("highway", "")
            is_road = (hw in major_hw) or (hw in minor_hw)
            if not is_bldg and not is_road:
                continue
            seen_ways.add(wid)
            pts = [nodes[nd.attrib["ref"]] for nd in w.findall("nd") if nd.attrib["ref"] in nodes]
            if is_road and len(pts) >= 2:
                roads.append((hw in major_hw, pts))
            if is_bldg and len(pts) >= 3:
                cx, cz = _polygon_centroid(pts)
                if abs(cx) <= 985.0 and abs(cz) <= 985.0:
                    buildings.append((wid, tags, pts))

    return buildings, roads


class _RoadSpatialIndex:
    def __init__(self, roads: list[tuple[bool, list[tuple[float, float]]]], cell: float = 32.0):
        self.cell = cell
        self.buckets: dict[tuple[int, int], list[tuple[bool, float, float, float, float]]] = defaultdict(list)
        for is_major, pts in roads:
            for i in range(len(pts) - 1):
                x0, z0 = pts[i]
                x1, z1 = pts[i + 1]
                if max(abs(x0), abs(x1)) > 1060.0 and max(abs(z0), abs(z1)) > 1060.0:
                    continue
                gx0 = int(math.floor(min(x0, x1) / cell)) - 1
                gx1 = int(math.floor(max(x0, x1) / cell)) + 1
                gz0 = int(math.floor(min(z0, z1) / cell)) - 1
                gz1 = int(math.floor(max(z0, z1) / cell)) + 1
                seg = (is_major, x0, z0, x1, z1)
                for gx in range(gx0, gx1 + 1):
                    for gz in range(gz0, gz1 + 1):
                        self.buckets[(gx, gz)].append(seg)

    def hits_road(self, cx: float, cz: float, short_len: float) -> bool:
        gx = int(math.floor(cx / self.cell))
        gz = int(math.floor(cz / self.cell))
        pad_major = 4.0 + 0.5 * short_len
        pad_minor = 2.5 + 0.35 * short_len
        pmaj2 = pad_major * pad_major
        pmin2 = pad_minor * pad_minor
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for is_major, x0, z0, x1, z1 in self.buckets.get((gx + dx, gz + dz), ()):
                    d2 = _point_to_segment_dist_sq(cx, cz, x0, z0, x1, z1)
                    if d2 < (pmaj2 if is_major else pmin2):
                        return True
        return False


class _PlacementGrid:
    def __init__(self, cell: float = 48.0):
        self.cell = cell
        self.buckets: dict[tuple[int, int], list[tuple[float, float, float]]] = defaultdict(list)

    def overlaps(self, cx: float, cz: float, diag: float) -> bool:
        gx = int(math.floor(cx / self.cell))
        gz = int(math.floor(cz / self.cell))
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for ox, oz, odiag in self.buckets.get((gx + dx, gz + dz), ()):
                    min_sep = 0.45 * (diag + odiag)
                    if (cx - ox) ** 2 + (cz - oz) ** 2 < min_sep * min_sep:
                        return True
        return False

    def add(self, cx: float, cz: float, diag: float):
        self.buckets[(int(math.floor(cx / self.cell)), int(math.floor(cz / self.cell)))].append((cx, cz, diag))


def _choose_best_spec(
    pool: list[MeshSpec],
    long_len: float,
    short_len: float,
    h_roof: float,
    way_id: str,
    top_k: int = 3,
) -> MeshSpec:
    scored = []
    for s in pool:
        score = abs(s.long_len - long_len) + abs(s.short_len - short_len) + 0.5 * abs(s.h_y - h_roof)
        scored.append((score, s.name, s))
    scored.sort(key=lambda item: (item[0], item[1]))
    k = min(top_k, len(scored))
    # Only mix among top-k when they are reasonably close to the best fit
    best_score = scored[0][0]
    eligible = [item[2] for item in scored[:k] if item[0] <= best_score + 4.5]
    return eligible[_stable_hash_idx(way_id, len(eligible))]


def generate_ww2_osm_buildings(
    hp: np.ndarray,
    sample_h,
    osm_cache_dir: str,
    ndmp_dir: str,
    cp_positions: list[tuple[float, float]],
    spawner_positions: list[tuple[float, float]],
    bunker_positions: list[tuple[float, float]],
) -> tuple[list[tuple[str, float, float, float, float, float, float, float]], dict]:
    """Generate WWII European FH2 buildings aligned directly to real OSM footprints & nDMP heights.

    Returns:
      placed: list of (template, pos_x, pos_y, pos_z, yaw_deg, osm_cx, osm_cz, clear_radius)
      stats: summary dictionary for logging/assertions
    """
    buildings, roads = _load_osm_data(osm_cache_dir)
    ndmp = _NdmpSampler(ndmp_dir)
    road_idx = _RoadSpatialIndex(roads)
    grid = _PlacementGrid()

    # Exact dry-land distance from carved river channel in meters (2m/px heightmap)
    water_mask = hp <= SEA_WATER_LEVEL + 0.45
    dist_from_water_m = distance_transform_edt(~water_mask) * 2.0

    def is_dry_and_clear(cx: float, cz: float, spec: MeshSpec, check_road: bool = True, min_water_m: float = 6.0) -> bool:
        if abs(cx) > 945.0 or abs(cz) > 945.0:
            return False
        col = int(np.clip(round((cx + 1024.0) / 2.0), 0, 1024))
        row = int(np.clip(round((cz + 1024.0) / 2.0), 0, 1024))
        if water_mask[row, col] or dist_from_water_m[row, col] < min_water_m:
            return False
        if sample_h(cx, cz) < SEA_WATER_LEVEL + 0.45:
            return False
        for px, pz in cp_positions:
            if (cx - px) ** 2 + (cz - pz) ** 2 < 20.0 * 20.0:
                return False
        for sx, sz in spawner_positions:
            if (cx - sx) ** 2 + (cz - sz) ** 2 < 11.0 * 11.0:
                return False
        for bx, bz in bunker_positions:
            if (cx - bx) ** 2 + (cz - bz) ** 2 < 10.0 * 10.0:
                return False
        for bcx, bcz, byaw, bhalf in BRIDGE_ZONES:
            if (cx - bcx) ** 2 + (cz - bcz) ** 2 < 26.0 * 26.0:
                return False
            rad = math.radians(byaw)
            ux, uz = math.sin(rad), math.cos(rad)
            for sign in (-1.0, 1.0):
                ex, ez = bcx + sign * bhalf * ux, bcz + sign * bhalf * uz
                if (cx - ex) ** 2 + (cz - ez) ** 2 < 14.0 * 14.0:
                    return False
        if check_road and road_idx.hits_road(cx, cz, spec.short_len):
            return False
        return True

    # Precompute OBB and nDMP roof height for every OSM building
    parsed = []
    for wid, tags, pts in buildings:
        cx, cz, long_len, short_len, ux, uz, area = _min_area_obb(pts)
        h_roof = ndmp.sample_bbox_p90(pts, default=7.5)
        parsed.append((wid, tags, pts, cx, cz, long_len, short_len, ux, uz, area, h_roof))

    placed: list[tuple[str, float, float, float, float, float, float, float]] = []
    cat_counts: Counter = Counter()
    churches_placed: list[tuple[str, str, float, float]] = []
    mill_halls_placed = 0
    chimneys_placed = 0
    tanks_placed = 0

    def try_place(spec: MeshSpec, cx: float, cz: float, ux: float, uz: float, check_road: bool = True, min_water_m: float = 6.0, allow_overlap: bool = False) -> bool:
        if not is_dry_and_clear(cx, cz, spec, check_road=check_road, min_water_m=min_water_m):
            return False
        if not allow_overlap and grid.overlaps(cx, cz, spec.diag):
            return False
        yaw = _compute_yaw_deg(spec, ux, uz)
        pos_x, pos_z = _compensate_centroid(spec, cx, cz, yaw)
        if abs(pos_x) > 945.0 or abs(pos_z) > 945.0:
            return False
        pos_y = _compute_grounded_y(spec, cx, cz, yaw, sample_h)
        clear_r = max(4.0, 0.48 * spec.diag)
        placed.append((spec.name, pos_x, pos_y, pos_z, yaw, cx, cz, clear_r))
        grid.add(cx, cz, spec.diag)
        cat_counts[spec.category] += 1
        return True

    # Priority 1: Historic Churches & Chapels (Sv. Urh & Kapela sv. Mihaela)
    ind_items = []
    regular_items = []
    for item in parsed:
        wid, tags, pts, cx, cz, long_len, short_len, ux, uz, area, h_roof = item
        btype = tags.get("building", "").lower()
        amenity = tags.get("amenity", "").lower()
        name = tags.get("name", "")
        if btype in ("church", "chapel") or amenity == "place_of_worship":
            spec = WW2_CATALOG["eu_church1"] if long_len >= 18.0 else WW2_CATALOG["horgne_church"]
            # Real churches must be placed even if tight to cemetery wall/lane
            if try_place(spec, cx, cz, ux, uz, check_road=False, min_water_m=4.0, allow_overlap=False):
                churches_placed.append((name or btype, spec.name, cx, cz))
            continue
        is_ind = (
            btype in ("industrial", "manufacture", "warehouse", "factory")
            or area >= 1200.0
            or long_len >= 42.0
        )
        if is_ind:
            ind_items.append(item)
        else:
            regular_items.append(item)

    # Priority 2: Large Industrial / Papirnica Vevce Complexes (sub-halls strictly inside OSM polygon)
    ind_items.sort(key=lambda x: -x[9])  # largest area first
    for item in ind_items:
        wid, tags, pts, cx, cz, long_len, short_len, ux, uz, area, h_roof = item
        btype = tags.get("building", "").lower()
        name = tags.get("name", "")
        is_papirnica = ("papirnica" in name.lower()) or (wid in ("93723159", "930336222", "930336221"))

        if area < 900.0 and long_len < 42.0:
            spec = _choose_best_spec(INDUSTRIAL_POOL, long_len, short_len, h_roof, wid, top_k=3)
            if try_place(spec, cx, cz, ux, uz, check_road=True):
                if is_papirnica:
                    mill_halls_placed += 1
            continue

        # Pack WWII industrial halls on an OBB-aligned grid strictly inside the OSM polygon
        vx, vz = -uz, ux
        # Project polygon vertices onto (u, v) centered at (cx, cz)
        us = [(p[0] - cx) * ux + (p[1] - cz) * uz for p in pts]
        vs = [(p[0] - cx) * vx + (p[1] - cz) * vz for p in pts]
        u_min, u_max = min(us), max(us)
        v_min, v_max = min(vs), max(vs)

        step_u = 36.0
        step_v = 26.0
        local_placed = 0
        # Start near center and sweep outward
        u_vals = []
        u0 = 0.0
        while u0 <= max(abs(u_min), abs(u_max)) + 1.0:
            u_vals.append(u0)
            if u0 > 0:
                u_vals.append(-u0)
            u0 += step_u
        v_vals = []
        v0 = 0.0
        while v0 <= max(abs(v_min), abs(v_max)) + 1.0:
            v_vals.append(v0)
            if v0 > 0:
                v_vals.append(-v0)
            v0 += step_v

        for u_off in u_vals:
            for v_off in v_vals:
                if local_placed >= 10:
                    break
                px = cx + u_off * ux + v_off * vx
                pz = cz + u_off * uz + v_off * vz
                if not _point_in_polygon(px, pz, pts):
                    continue
                if btype == "garages":
                    spec = WW2_CATALOG["open_garage"]
                elif btype == "school":
                    spec = WW2_CATALOG["ru_govermentbuilding"] if local_placed % 2 == 0 else WW2_CATALOG["village_house_001"]
                elif btype == "commercial":
                    spec = [WW2_CATALOG["ru_govermentbuilding"], WW2_CATALOG["village_house_001"], WW2_CATALOG["village_house_002"]][local_placed % 3]
                else:
                    # Industrial / Papirnica Vevce / Warehouse
                    spec = INDUSTRIAL_POOL[(local_placed + _stable_hash_idx(wid, len(INDUSTRIAL_POOL))) % len(INDUSTRIAL_POOL)]

                if try_place(spec, px, pz, ux, uz, check_road=False, min_water_m=6.0):
                    local_placed += 1
                    if is_papirnica or (-410.0 <= px <= -40.0 and 150.0 <= pz <= 630.0):
                        mill_halls_placed += 1

                # Place iconic chimneys & industrial tanks strictly inside Papirnica Vevce polygons
                if is_papirnica and chimneys_placed < 2:
                    for ch_off_u, ch_off_v in ((14.0, 14.0), (-14.0, 14.0), (0.0, 18.0), (18.0, -10.0)):
                        tx = px + ch_off_u * ux + ch_off_v * vx
                        tz = pz + ch_off_u * uz + ch_off_v * vz
                        if _point_in_polygon(tx, tz, pts) and try_place(WW2_CATALOG["indst_chimney"], tx, tz, ux, uz, check_road=False, min_water_m=6.0):
                            chimneys_placed += 1
                            break
                if is_papirnica and tanks_placed < 3:
                    for tk_name in ("fueltank_6metersmall", "oiltank_big"):
                        tk_spec = WW2_CATALOG[tk_name]
                        for tk_u, tk_v in ((-16.0, -14.0), (16.0, -14.0), (0.0, -18.0)):
                            tx = px + tk_u * ux + tk_v * vx
                            tz = pz + tk_u * uz + tk_v * vz
                            if _point_in_polygon(tx, tz, pts) and try_place(tk_spec, tx, tz, ux, uz, check_road=False, min_water_m=6.0):
                                tanks_placed += 1
                                break
                        if tanks_placed >= 3:
                            break
            if local_placed >= 10:
                break

        # Fallback: if no grid point landed inside a narrow/odd polygon, try centroid directly
        if local_placed == 0:
            spec = _choose_best_spec(INDUSTRIAL_POOL, long_len, short_len, h_roof, wid, top_k=3)
            if try_place(spec, cx, cz, ux, uz, check_road=False, min_water_m=6.0):
                if is_papirnica:
                    mill_halls_placed += 1

    # Priority 3: Houses, Civic/Apartments, Barns & Sheds (largest area first)
    regular_items.sort(key=lambda x: -x[9])
    for item in regular_items:
        wid, tags, pts, cx, cz, long_len, short_len, ux, uz, area, h_roof = item
        btype = tags.get("building", "yes").lower()

        if btype in ("barn", "farm_auxiliary", "stable", "cowshed"):
            pool = BARN_POOL
        elif btype in ("shed", "garage", "garages", "carport", "hut", "greenhouse") or area < 45.0:
            pool = SHED_POOL
        elif btype in ("apartments", "public", "school", "civic", "commercial") or (h_roof >= 12.5 and long_len >= 15.0):
            pool = LARGE_POOL
        else:
            pool = HOUSE_POOL

        spec = _choose_best_spec(pool, long_len, short_len, h_roof, wid, top_k=3)
        try_place(spec, cx, cz, ux, uz, check_road=True, min_water_m=6.0)

    stats = {
        "osm_total": len(parsed),
        "placed_total": len(placed),
        "churches": churches_placed,
        "mill_halls": mill_halls_placed,
        "chimneys": chimneys_placed,
        "tanks": tanks_placed,
        "by_category": dict(cat_counts),
        "by_template": dict(Counter(p[0] for p in placed)),
    }
    return placed, stats
