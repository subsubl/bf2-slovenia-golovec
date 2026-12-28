#!/usr/bin/env python3
"""
WWII May 1945 Ljubljana real Refractor 2 engine roads (`CompiledRoads.con` +
native binary `Roads/*_compiled.mesh`) and zero-hole drivable bridge builder.

Surface classification (authentic May 1945 southeastern Ljubljana):
  - `lebisey_mainroad`     (7.0 m, weathered 1945 tarmac): Litijska cesta,
                            Pot heroja Trtnika, Vevska cesta (main arterials only)
  - `zuydcoot_paved`       (7.5 m, granite cobble/setts): bridge approaches &
                            Papirnica Vevce factory courtyard
  - `zuydcoot_smallpaved`  (6.0 m, granite cobble/setts): historic town/mill cores
                            (Vevce, Papirniski trg, Zadvor, Dobrunjska & Kaseljska cesta)
  - `Ihantala_countryroad` (5.0 m, macadam limestone gravel): residential & rural roads
  - `Bessin_DirtRoad`      (4.2 m, packed gravel/dirt): rural service lanes
  - `phl_small_path`       (3.2 m, dirt track): Golovec Ridge & meadow farm tracks
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
import glob
import math
import os
import struct
import xml.etree.ElementTree as ET

import numpy as np
from pyproj import Transformer
from scipy.ndimage import distance_transform_edt

ORIGIN_E_V2 = 468678.0
ORIGIN_N_V2 = 100466.0
SEA_WATER_LEVEL = 269.50


@dataclass(frozen=True)
class BridgeSpec:
    name: str
    kind: str          # "ironbridge" | "woodsteel" | "stone"
    cx: float
    cz: float
    yaw_deg: float     # direction of bridge deck local +Z
    y_road: float      # target flat roadway elevation (meters)
    deck_half: float   # open span half-length along centerline (meters)
    abut_half: float   # total length including abutment lip (meters)
    half_w: float      # roadway half-width (meters)


# All 3 real Ljubljanica bridges inside our 2km x 2km V2/WW2 map window
WW2_BRIDGES: tuple[BridgeSpec, ...] = (
    # Bridge 1: Papirnica Vevce Mill Bridge — FH2 single-piece 56m WWII steel truss (`ironbridge`)
    # Exact colmesh: Z=[-28.10,+27.92], W=5.93m, dead-flat deck Y=+3.62m -> obj_y=268.88m
    BridgeSpec(
        name="Papirnica_Vevce_Mill_Bridge",
        kind="ironbridge",
        cx=-232.0,
        cz=576.8,
        yaw_deg=116.0,
        y_road=272.50,
        deck_half=27.5,
        abut_half=28.0,
        half_w=3.2,
    ),
    # Bridge 2: Vevce Main Bridge (Pot heroja Trtnika) — 5x woodsteel_bridge_segment + 2x head
    # Exact colmesh: segment 10m (Y=+0.14m -> 273.36m), head 5m (Y=+4.89m -> 268.61m), W=8.32m
    BridgeSpec(
        name="Vevce_Main_Bridge",
        kind="woodsteel",
        cx=-97.4,
        cz=591.0,
        yaw_deg=6.8,
        y_road=273.50,
        deck_half=25.0,
        abut_half=29.5,
        half_w=4.3,
    ),
    # Bridge 3: Zadvor South Crossing — 3x lrg_stonebridge + 2x lrg_stonebridge_head
    # Exact colmesh: seg 18m (Y=+4.77m -> 267.53m), head 2.76m (Y=+4.77m -> 267.53m), W=15.66m
    BridgeSpec(
        name="Zadvor_South_Bridge",
        kind="stone",
        cx=358.0,
        cz=-72.0,
        yaw_deg=12.0,
        y_road=272.30,
        deck_half=27.0,
        abut_half=29.76,
        half_w=8.0,
    ),
)

# Verified non-snow WWII FH2 road templates (all have *_compiled.con & verified DDS textures)
SURFACE_SPECS = {
    "railroad":     ("tramway",              3.2, 4),
    "asphalt_1945": ("lebisey_mainroad",     7.0, 4),
    "cobble_wide":  ("zuydcoot_paved",       7.5, 3),
    "cobble":       ("zuydcoot_smallpaved",  6.0, 2),
    "track":        ("phl_small_path",       3.2, 2),
    "forest_path":  ("Ihantala_path",        2.4, 2),
    "makadam":      ("Ihantala_countryroad", 5.0, 1),
    "makadam_lane": ("Bessin_DirtRoad",      4.2, 1),
}

ARTERIAL_NAMES = {
    "litijska cesta",
    "pot heroja trtnika",
    "vevška cesta",
    "vevska cesta",
}
COBBLE_TERTIARY_NAMES = {
    "dobrunjska cesta",
    "kašeljska cesta",
    "kaseljska cesta",
    "cesta ii. grupe odredov",
    "cesta 13. julija",
}


def generate_ww2_bridge_statics() -> list[tuple[str, float, float, float, float]]:
    """Return exact (template, x, y, z, yaw_deg) placements for all 3 drivable bridges."""
    out: list[tuple[str, float, float, float, float]] = []
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        if b.kind == "ironbridge":
            out.append(("ironbridge", b.cx, b.y_road - 3.62, b.cz, b.yaw_deg))
        elif b.kind == "woodsteel":
            seg_y = b.y_road - 0.14
            head_y = b.y_road - 4.89
            for d in (-20.0, -10.0, 0.0, 10.0, 20.0):
                out.append(("woodsteel_bridge_segment", b.cx + d * ux, seg_y, b.cz + d * uz, b.yaw_deg))
            # South/negative abutment: yaw flipped 180 deg so sloped tip faces outward (-d)
            out.append(("woodsteel_bridge_head", b.cx - 25.0 * ux, head_y, b.cz - 25.0 * uz, b.yaw_deg - 180.0))
            out.append(("woodsteel_bridge_head", b.cx + 25.0 * ux, head_y, b.cz + 25.0 * uz, b.yaw_deg))
        elif b.kind == "stone":
            y_obj = b.y_road - 4.77
            for d in (-18.0, 0.0, 18.0):
                out.append(("lrg_stonebridge", b.cx + d * ux, y_obj, b.cz + d * uz, b.yaw_deg))
            out.append(("lrg_stonebridge_head", b.cx - 28.38 * ux, y_obj, b.cz - 28.38 * uz, b.yaw_deg - 180.0))
            out.append(("lrg_stonebridge_head", b.cx + 28.38 * ux, y_obj, b.cz + 28.38 * uz, b.yaw_deg))
        else:
            raise ValueError(f"Unknown bridge kind: {b.kind}")
    return out


def make_height_sampler(hp_m: np.ndarray):
    """Return fast bilinear height sampler over 1025x1025 heightmap in meters."""
    def sample_h(wx: float, wz: float) -> float:
        col = min(max((wx + 1024.0) * 0.5, 0.0), 1024.0)
        row = min(max((wz + 1024.0) * 0.5, 0.0), 1024.0)
        r0 = min(int(row), 1023)
        c0 = min(int(col), 1023)
        dr = row - r0
        dc = col - c0
        return float(
            (1.0 - dr) * (1.0 - dc) * hp_m[r0, c0]
            + (1.0 - dr) * dc * hp_m[r0, c0 + 1]
            + dr * (1.0 - dc) * hp_m[r0 + 1, c0]
            + dr * dc * hp_m[r0 + 1, c0 + 1]
        )
    return sample_h


def _is_inside_bridge_span(wx: float, wz: float, span_margin: float = -1.0, lat_margin: float = 3.0) -> bool:
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        vx, vz = math.cos(rad), -math.sin(rad)
        dx, dz = wx - b.cx, wz - b.cz
        along = abs(dx * ux + dz * uz)
        across = abs(dx * vx + dz * vz)
        if along < (b.deck_half + span_margin) and across < (b.half_w + lat_margin):
            return True
    return False


def _near_any_bridge(wx: float, wz: float, dist: float = 55.0) -> bool:
    d2 = dist * dist
    for b in WW2_BRIDGES:
        if (wx - b.cx) ** 2 + (wz - b.cz) ** 2 <= d2:
            return True
    return False


def _classify_surface(tags: dict, pts: list[tuple[float, float]]) -> str | None:
    hw = tags.get("highway", "").lower()
    if hw not in ("secondary", "secondary_link", "tertiary", "tertiary_link", "unclassified", "residential", "living_street", "service", "track", "path", "bridleway"):
        return None
    name = tags.get("name", "").lower().strip()
    mid_x = sum(p[0] for p in pts) / len(pts)
    mid_z = sum(p[1] for p in pts) / len(pts)

    if hw in ("secondary", "secondary_link"):
        return "asphalt_1945"
    if hw in ("tertiary", "tertiary_link"):
        if name in ARTERIAL_NAMES:
            return "asphalt_1945"
        if _near_any_bridge(mid_x, mid_z, 65.0):
            return "cobble_wide"
        return "cobble"

    # Historic Papirnica Vevce factory courtyard & direct bridge approaches -> granite cobbles
    if _near_any_bridge(mid_x, mid_z, 55.0) and hw in ("unclassified", "residential", "service"):
        return "cobble_wide"
    if (-390.0 <= mid_x <= -60.0 and 200.0 <= mid_z <= 640.0) and hw in ("unclassified", "residential", "service"):
        return "cobble_wide"

    if hw in ("track", "bridleway"):
        return "track"
    if hw == "path":
        return "forest_path"
    if hw == "service":
        return "makadam_lane"
    if name in COBBLE_TERTIARY_NAMES:
        return "cobble"
    # Historic village cores (Vevce/Papirniski trg, Zadvor center) get granite cobbles
    if hw in ("residential", "living_street"):
        if (-340.0 <= mid_x <= -30.0 and 620.0 <= mid_z <= 860.0) or (260.0 <= mid_x <= 420.0 and -220.0 <= mid_z <= -90.0):
            return "cobble"
        return "makadam"
    return "makadam"


def _resample_polyline(pts: list[tuple[float, float]], step: float = 4.0) -> list[tuple[float, float]]:
    if len(pts) < 2:
        return pts
    # 1 gentle Chaikin pass on interior vertices only (endpoints preserved exact!)
    if len(pts) >= 3:
        soft = [pts[0]]
        for i in range(len(pts) - 1):
            p0, p1 = pts[i], pts[i + 1]
            if i > 0:
                soft.append((0.75 * p0[0] + 0.25 * p1[0], 0.75 * p0[1] + 0.25 * p1[1]))
            if i < len(pts) - 2:
                soft.append((0.25 * p0[0] + 0.75 * p1[0], 0.25 * p0[1] + 0.75 * p1[1]))
        soft.append(pts[-1])
        pts = soft

    out = [pts[0]]
    acc = 0.0
    for i in range(len(pts) - 1):
        x0, z0 = pts[i]
        x1, z1 = pts[i + 1]
        seg = math.hypot(x1 - x0, z1 - z0)
        if seg < 1e-4:
            continue
        rem = seg
        cx, cz = x0, z0
        ux, uz = (x1 - x0) / seg, (z1 - z0) / seg
        while acc + rem >= step:
            need = step - acc
            cx += ux * need
            cz += uz * need
            out.append((cx, cz))
            rem -= need
            acc = 0.0
        acc += rem
    if math.hypot(out[-1][0] - pts[-1][0], out[-1][1] - pts[-1][1]) > 0.5:
        out.append(pts[-1])
    return out


def _polyline_length(pts: list[tuple[float, float]]) -> float:
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def _merge_connected_polylines(items: list[tuple[str, list[tuple[float, float]]]]) -> list[tuple[str, list[tuple[float, float]]]]:
    """Merge chains of the same surface class sharing endpoints (<0.6 m, turn angle < 70 deg)."""
    by_surf: dict[str, list[list[tuple[float, float]]]] = defaultdict(list)
    for surf, pts in items:
        if len(pts) >= 2:
            by_surf[surf].append(list(pts))

    def _dir(a, b):
        dx, dz = b[0] - a[0], b[1] - a[1]
        l = math.hypot(dx, dz)
        return (dx / l, dz / l) if l > 1e-6 else (0.0, 0.0)

    def _dot(u, v):
        return u[0] * v[0] + u[1] * v[1]

    cos_lim = math.cos(math.radians(70.0))
    merged_all: list[tuple[str, list[tuple[float, float]]]] = []

    for surf, chains in by_surf.items():
        used = [False] * len(chains)
        for i in range(len(chains)):
            if used[i]:
                continue
            used[i] = True
            cur = list(chains[i])
            changed = True
            while changed and _polyline_length(cur) < 600.0:
                changed = False
                for j in range(len(chains)):
                    if used[j]:
                        continue
                    cand = chains[j]
                    # Try extending tail of cur
                    if math.hypot(cur[-1][0] - cand[0][0], cur[-1][1] - cand[0][1]) < 0.6:
                        if _dot(_dir(cur[-2], cur[-1]), _dir(cand[0], cand[1])) >= cos_lim:
                            cur.extend(cand[1:])
                            used[j] = True
                            changed = True
                            break
                    if math.hypot(cur[-1][0] - cand[-1][0], cur[-1][1] - cand[-1][1]) < 0.6:
                        rc = list(reversed(cand))
                        if _dot(_dir(cur[-2], cur[-1]), _dir(rc[0], rc[1])) >= cos_lim:
                            cur.extend(rc[1:])
                            used[j] = True
                            changed = True
                            break
                    # Try extending head of cur
                    if math.hypot(cur[0][0] - cand[-1][0], cur[0][1] - cand[-1][1]) < 0.6:
                        if _dot(_dir(cand[-2], cand[-1]), _dir(cur[0], cur[1])) >= cos_lim:
                            cur = cand[:-1] + cur
                            used[j] = True
                            changed = True
                            break
                    if math.hypot(cur[0][0] - cand[0][0], cur[0][1] - cand[0][1]) < 0.6:
                        rc = list(reversed(cand))
                        if _dot(_dir(rc[-2], rc[-1]), _dir(cur[0], cur[1])) >= cos_lim:
                            cur = rc[:-1] + cur
                            used[j] = True
                            changed = True
                            break
            merged_all.append((surf, cur))
    return merged_all


def _split_polyline_on_dry_land(
    pts: list[tuple[float, float]],
    hp_m: np.ndarray,
    is_connector: bool = False,
) -> list[list[tuple[float, float]]]:
    """Split road polylines at map bounds, water edges, and open bridge spans."""
    sample_h = make_height_sampler(hp_m)
    segs: list[list[tuple[float, float]]] = []
    cur: list[tuple[float, float]] = []

    dense = _resample_polyline(pts, step=3.5)
    for x, z in dense:
        in_bounds = abs(x) <= 955.0 and abs(z) <= 955.0
        if is_connector:
            ok = in_bounds
        else:
            on_dry = sample_h(x, z) > (SEA_WATER_LEVEL + 0.35)
            in_span = _is_inside_bridge_span(x, z, span_margin=-1.0, lat_margin=3.0)
            ok = in_bounds and on_dry and not in_span
        if ok:
            cur.append((x, z))
        else:
            if len(cur) >= 2:
                segs.append(cur)
            cur = []
    if len(cur) >= 2:
        segs.append(cur)
    return segs


def extract_ww2_road_network(
    osm_cache_dir: str,
    hp_m_raw: np.ndarray,
    max_splines: int = 450,
) -> tuple[list[tuple[str, list[tuple[float, float]], bool]], dict]:
    """Extract classified 1945 Ljubljana road polylines (pre- and post-bridge grading).

    Returns list of (surface_key, pts, is_bridge_connector).
    """
    tf = Transformer.from_crs("EPSG:4326", "EPSG:3794", always_xy=True)
    nodes: dict[str, tuple[float, float]] = {}
    seen_ways: set[str] = set()
    raw_roads: list[tuple[str, list[tuple[float, float]]]] = []

    for xp in sorted(glob.glob(os.path.join(osm_cache_dir, "osm_*.xml"))):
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
            is_rail = tags.get("railway") == "rail"
            if "highway" not in tags and not is_rail:
                continue
            seen_ways.add(wid)
            pts = [nodes[nd.attrib["ref"]] for nd in w.findall("nd") if nd.attrib["ref"] in nodes]
            if len(pts) < 2:
                continue
            if not any(abs(x) <= 980.0 and abs(z) <= 980.0 for x, z in pts):
                continue
            if is_rail:
                raw_roads.append(("railroad", pts))
                continue
            surf = _classify_surface(tags, pts)
            if surf is None:
                continue
            if surf == "makadam_lane" and _polyline_length(pts) < 25.0:
                continue
            raw_roads.append((surf, pts))

    merged = _merge_connected_polylines(raw_roads)

    # Note: bridge connectors are added unconditionally and always kept
    connectors: list[tuple[str, list[tuple[float, float]], bool]] = []
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        for sign in (-1.0, 1.0):
            p0 = (b.cx + sign * (b.deck_half - 0.5) * ux, b.cz + sign * (b.deck_half - 0.5) * uz)
            p1 = (b.cx + sign * (b.deck_half + 16.0) * ux, b.cz + sign * (b.deck_half + 16.0) * uz)
            connectors.append(("cobble_wide", [p0, p1], True))

    clipped: list[tuple[str, list[tuple[float, float]], bool]] = []
    for surf, pts in merged:
        min_len = 8.0 if surf in ("track", "forest_path") else 12.0
        for seg in _split_polyline_on_dry_land(pts, hp_m_raw, is_connector=False):
            if _polyline_length(seg) >= min_len:
                clipped.append((surf, seg, False))

    # Prioritize by surface importance then length so key arterials/cobbles/village roads always fit
    clipped.sort(key=lambda item: (-SURFACE_SPECS[item[0]][2], -_polyline_length(item[1])))
    keep_budget = max(0, max_splines - len(connectors))
    final = connectors + clipped[:keep_budget]

    len_by_surf = Counter()
    cnt_by_surf = Counter()
    for surf, pts, _ in final:
        len_by_surf[surf] += _polyline_length(pts)
        cnt_by_surf[surf] += 1

    stats = {
        "spline_count": len(final),
        "raw_ways": len(raw_roads),
        "merged_ways": len(merged),
        "counts_by_surface": dict(cnt_by_surf),
        "km_by_surface": {k: round(v / 1000.0, 2) for k, v in len_by_surf.items()},
        "total_km": round(sum(len_by_surf.values()) / 1000.0, 2),
    }
    return final, stats


def grade_bridge_approaches_and_roads(
    hp_m_in: np.ndarray,
    roads: list[tuple[str, list[tuple[float, float]], bool]],
) -> np.ndarray:
    """Create solid zero-hole causeways at all 3 bridges & gently flatten drivable roadbeds.

    Critically, bridge causeway grading does NOT mask out river pixels inside the approach
    zone so no underwater holes ever appear before bridge abutments!
    """
    hp = hp_m_in.astype(np.float64).copy()
    yy, xx = np.mgrid[0:1025, 0:1025]
    wx_grid = xx.astype(np.float64) * 2.0 - 1024.0
    wz_grid = yy.astype(np.float64) * 2.0 - 1024.0

    # 1. Gentle cross-slope flattening on dry roadbeds (before bridge causeways so bridges win cleanly)
    sample_h = make_height_sampler(hp)
    for surf, pts, is_conn in roads:
        if is_conn or surf in ("track", "forest_path"):
            continue
        width = SURFACE_SPECS[surf][1]
        half_flat = 0.5 * width + 1.0
        half_outer = half_flat + 4.0
        strength = 0.55 if surf in ("asphalt_1945", "cobble_wide", "cobble") else 0.35
        dense = _resample_polyline(pts, step=4.0)
        for px, pz in dense:
            h_ctr = sample_h(px, pz)
            if h_ctr <= SEA_WATER_LEVEL + 1.2:
                continue
            r0 = max(0, int(math.floor((pz - half_outer + 1024.0) * 0.5)))
            r1 = min(1024, int(math.ceil((pz + half_outer + 1024.0) * 0.5)))
            c0 = max(0, int(math.floor((px - half_outer + 1024.0) * 0.5)))
            c1 = min(1024, int(math.ceil((px + half_outer + 1024.0) * 0.5)))
            sub_x = wx_grid[r0 : r1 + 1, c0 : c1 + 1]
            sub_z = wz_grid[r0 : r1 + 1, c0 : c1 + 1]
            sub_h = hp[r0 : r1 + 1, c0 : c1 + 1]
            dist = np.hypot(sub_x - px, sub_z - pz)
            dry_ok = sub_h > (SEA_WATER_LEVEL + 0.9)
            w = np.clip((half_outer - dist) / (half_outer - half_flat), 0.0, 1.0) * strength * dry_ok
            hp[r0 : r1 + 1, c0 : c1 + 1] = (1.0 - w) * sub_h + w * h_ctr

    # 2. Solid, zero-hole bridge causeways & cosine-eased approach ramps (NO river-mask cutout!)
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        vx, vz = math.cos(rad), -math.sin(rad)

        # Restrict window around bridge for speed
        span_max = b.deck_half + 32.0
        r0 = max(0, int(math.floor((b.cz - span_max + 1024.0) * 0.5)))
        r1 = min(1024, int(math.ceil((b.cz + span_max + 1024.0) * 0.5)))
        c0 = max(0, int(math.floor((b.cx - span_max + 1024.0) * 0.5)))
        c1 = min(1024, int(math.ceil((b.cx + span_max + 1024.0) * 0.5)))

        dx = wx_grid[r0 : r1 + 1, c0 : c1 + 1] - b.cx
        dz = wz_grid[r0 : r1 + 1, c0 : c1 + 1] - b.cz
        along = np.abs(dx * ux + dz * uz)
        across = np.abs(dx * vx + dz * vz)
        sub_h = hp[r0 : r1 + 1, c0 : c1 + 1]

        target_lip = b.y_road - 0.04
        lip_start = b.deck_half - 2.0
        lip_end = b.deck_half + 4.5
        ramp_end = b.deck_half + 26.0
        core_w = b.half_w + 1.8
        shoulder_w = b.half_w + 4.5
        outer_w = b.half_w + 11.5

        # Along-axis weight: 1.0 solidly across abutment lip, cosine taper out to ramp_end
        w_along = np.zeros_like(along)
        in_lip = (along >= lip_start) & (along <= lip_end)
        in_ramp = (along > lip_end) & (along <= ramp_end)
        w_along[in_lip] = 1.0
        t_ramp = (along[in_ramp] - lip_end) / (ramp_end - lip_end)
        w_along[in_ramp] = 0.5 * (1.0 + np.cos(np.pi * t_ramp))

        # Slight taper under the very tip (lip_start..lip_start+1.5) so channel stays deep right under span
        in_lip_edge = (along >= lip_start) & (along < lip_start + 1.5)
        w_along[in_lip_edge] = np.clip((along[in_lip_edge] - lip_start) / 1.5, 0.0, 1.0)

        # Across-axis weight: 1.0 flat across road core, smooth shoulder drop-off to outer_w
        w_across = np.zeros_like(across)
        w_across[across <= core_w] = 1.0
        in_sh = (across > core_w) & (across <= shoulder_w)
        w_across[in_sh] = 1.0 - 0.25 * ((across[in_sh] - core_w) / (shoulder_w - core_w))
        in_out = (across > shoulder_w) & (across <= outer_w)
        t_out = (across[in_out] - shoulder_w) / (outer_w - shoulder_w)
        w_across[in_out] = 0.75 * 0.5 * (1.0 + np.cos(np.pi * t_out))

        # Apply causeway raise/grade solidly over BOTH dry bank and carved river-edge pixels!
        w_total = w_along * w_across
        # Under the ramp past abut_half, never dig below natural bank if already near target, blend smoothly
        new_h = (1.0 - w_total) * sub_h + w_total * target_lip
        # Guarantee solid abutment lip right where road meets bridge deck (no hole, no step!)
        solid_lip = (along >= b.deck_half - 0.5) & (along <= b.deck_half + 4.5) & (across <= b.half_w + 1.5)
        new_h[solid_lip] = target_lip

        hp[r0 : r1 + 1, c0 : c1 + 1] = new_h

    return hp


def compile_road_spline_mesh(
    pts: list[tuple[float, float]],
    width: float,
    sample_h,
    step: float = 4.0,
) -> tuple[bytes, tuple[float, float, float]]:
    """Build exact Refractor 2 `0x00010004` `*_compiled.mesh` binary bytes.

    Returns (mesh_bytes, (cx, cy, cz)) where (cx, cy, cz) must be written verbatim to
    `object.absoluteposition` in `CompiledRoads.con`.
    """
    dense = _resample_polyline(pts, step=step)
    if len(dense) < 2:
        raise ValueError("Road spline needs at least 2 points")

    n_st = len(dense)
    arc = [0.0]
    for i in range(1, n_st):
        arc.append(arc[-1] + math.hypot(dense[i][0] - dense[i - 1][0], dense[i][1] - dense[i - 1][1]))
    total_len = max(arc[-1], 1e-4)

    # 5 cross-section samples per station: u = 0, 0.25, 0.5, 0.75, 1.0
    us = (0.0, 0.25, 0.5, 0.75, 1.0)
    n_lat = len(us)
    half_w = 0.5 * width

    wverts = []  # (wx, wy, wz, u, v, u, 2v, alpha)
    for i in range(n_st):
        if i == 0:
            tx, tz = dense[1][0] - dense[0][0], dense[1][1] - dense[0][1]
        elif i == n_st - 1:
            tx, tz = dense[-1][0] - dense[-2][0], dense[-1][1] - dense[-2][1]
        else:
            tx, tz = dense[i + 1][0] - dense[i - 1][0], dense[i + 1][1] - dense[i - 1][1]
        tlen = math.hypot(tx, tz)
        if tlen < 1e-6:
            tx, tz = 1.0, 0.0
        else:
            tx /= tlen
            tz /= tlen
        # Right-hand perpendicular vector in (X=East, Z=North)
        rx, rz = tz, -tx
        s = arc[i]
        alpha = min(1.0, s / 4.0, (total_len - s) / 4.0)
        v_coord = s / width
        for u in us:
            lat = (u - 0.5) * width
            vx = dense[i][0] + lat * rx
            vz = dense[i][1] + lat * rz
            vy = sample_h(vx, vz)
            wverts.append((vx, vy, vz, u, v_coord, u, 2.0 * v_coord, alpha))

    va = np.array(wverts, dtype=np.float32)
    bmin = va[:, :3].min(axis=0)
    bmax = va[:, :3].max(axis=0)
    ctr = 0.5 * (bmin + bmax)
    cx, cy, cz = float(ctr[0]), float(ctr[1]), float(ctr[2])
    diffs = va[:, :3] - ctr[None, :]
    radius = float(np.sqrt((diffs * diffs).sum(axis=1)).max())

    # Local positions
    va[:, 0] -= cx
    va[:, 1] -= cy
    va[:, 2] -= cz

    # Emit triangles grouped into chunks of 6 stations with verified upward +Y winding!
    indices: list[int] = []
    chunks: list[tuple[int, int, float, float, float, float]] = []
    st_per_chunk = 6

    for s0 in range(0, n_st - 1, st_per_chunk):
        s1 = min(n_st - 1, s0 + st_per_chunk)
        start_idx = len(indices)
        chunk_vids = set()
        for i in range(s0, s1):
            row0 = i * n_lat
            row1 = (i + 1) * n_lat
            for j in range(n_lat - 1):
                i00 = row0 + j
                i01 = row0 + j + 1
                i10 = row1 + j
                i11 = row1 + j + 1
                for a, b_i, c_i in ((i00, i10, i01), (i01, i10, i11)):
                    p0 = va[a, :3]
                    p1 = va[b_i, :3]
                    p2 = va[c_i, :3]
                    ny = float((p1[2] - p0[2]) * (p2[0] - p0[0]) - (p1[0] - p0[0]) * (p2[2] - p0[2]))
                    if ny < 0.0:
                        b_i, c_i = c_i, b_i
                    indices.extend((a, b_i, c_i))
                    chunk_vids.update((a, b_i, c_i))
        idx_cnt = len(indices) - start_idx
        if idx_cnt > 0:
            vlist = np.array(sorted(chunk_vids), dtype=np.int32)
            pts_w = va[vlist, :3] + ctr[None, :]
            c_min = pts_w.min(axis=0)
            c_max = pts_w.max(axis=0)
            c_ctr = 0.5 * (c_min + c_max)
            c_rad = float(np.sqrt(((pts_w - c_ctr[None, :]) ** 2).sum(axis=1)).max())
            chunks.append((start_idx, idx_cnt, c_rad, float(c_ctr[0]), float(c_ctr[1]), float(c_ctr[2])))

    n_verts = len(wverts)
    n_idx = len(indices)
    if n_verts >= 65535:
        raise ValueError(f"Road mesh vertex overflow ({n_verts} >= 65535)")

    header = struct.pack(
        "<I4f3f3fII",
        0x00010004,
        cx, cy, cz, radius,
        float(bmin[0]), float(bmin[1]), float(bmin[2]),
        float(bmax[0]), float(bmax[1]), float(bmax[2]),
        0,
        n_verts,
    )
    vbytes = va.astype("<f4").tobytes()
    ibytes = struct.pack("<I", n_idx) + np.array(indices, dtype="<u2").tobytes()
    cbytes = bytearray(struct.pack("<I", len(chunks)))
    for start_idx, idx_cnt, c_rad, ccx, ccy, ccz in chunks:
        cbytes.extend(struct.pack("<II4f", start_idx, idx_cnt, c_rad, ccx, ccy, ccz))

    mesh_bytes = header + vbytes + ibytes + bytes(cbytes)
    assert len(mesh_bytes) == 52 + n_verts * 32 + 4 + n_idx * 2 + 4 + len(chunks) * 24
    return mesh_bytes, (cx, cy, cz)


def build_ww2_compiled_roads(
    roads: list[tuple[str, list[tuple[float, float]], bool]],
    hp_m: np.ndarray,
    level_id_placeholder: str = "__LEVEL_ID__",
) -> tuple[str, dict[str, bytes], dict]:
    """Compile all 1945 Ljubljana road splines to `CompiledRoads.con` & `Roads/*_compiled.mesh`."""
    sample_h = make_height_sampler(hp_m)
    con_lines = ["rem *** Real May 1945 Ljubljana Engine Roads (FH2 CompiledRoads) ***", ""]
    mesh_files: dict[str, bytes] = {}
    tot_verts = 0
    tot_tris = 0
    tot_bytes = 0

    for idx, (surf, pts, is_conn) in enumerate(roads):
        tpl, width, _ = SURFACE_SPECS[surf]
        tag = f"br{idx:02d}" if is_conn else f"{surf[:4]}_{idx:03d}"
        mesh_name = f"ww2_{tag}_compiled.mesh"
        rel_key = f"Roads/{mesh_name}"
        mesh_bytes, (cx, cy, cz) = compile_road_spline_mesh(pts, width, sample_h, step=4.0 if not is_conn else 2.5)
        mesh_files[rel_key] = mesh_bytes

        nv = struct.unpack_from("<I", mesh_bytes, 48)[0]
        ni = struct.unpack_from("<I", mesh_bytes, 52 + nv * 32)[0]
        tot_verts += nv
        tot_tris += ni // 3
        tot_bytes += len(mesh_bytes)

        con_lines.append(f"object.create {tpl}")
        con_lines.append(f"object.geometry.loadMesh Levels\\{level_id_placeholder}\\Roads\\{mesh_name}")
        con_lines.append(f"object.absoluteposition {cx:.5f}/{cy:.5f}/{cz:.5f}")
        con_lines.append("")

    stats = {
        "meshes": len(mesh_files),
        "total_verts": tot_verts,
        "total_tris": tot_tris,
        "total_mb": round(tot_bytes / (1024 * 1024), 2),
    }
    return "\r\n".join(con_lines), mesh_files, stats


def prune_trees_on_roads(
    og_text: str,
    roads: list[tuple[str, list[tuple[float, float]], bool]],
) -> tuple[str, int]:
    """Remove OvergrowthCollision trees standing inside compiled roads or forest trails."""
    import re

    cell = 24.0
    grid: dict[tuple[int, int], list[tuple[float, float, float, float, float]]] = defaultdict(list)

    for surf, pts, _ in roads:
        half_clear = 0.5 * SURFACE_SPECS[surf][1] + 0.5
        hc2 = half_clear * half_clear
        for i in range(len(pts) - 1):
            x0, z0 = pts[i]
            x1, z1 = pts[i + 1]
            gx0 = int(math.floor((min(x0, x1) - half_clear) / cell))
            gx1 = int(math.floor((max(x0, x1) + half_clear) / cell))
            gz0 = int(math.floor((min(z0, z1) - half_clear) / cell))
            gz1 = int(math.floor((max(z0, z1) + half_clear) / cell))
            seg = (x0, z0, x1, z1, hc2)
            for gx in range(gx0, gx1 + 1):
                for gz in range(gz0, gz1 + 1):
                    grid[(gx, gz)].append(seg)

    pruned = 0
    block_re = re.compile(
        r"Object\.create\s+\S+\s*\r?\n"
        r"Object\.absoluteTransformation\s+\[[^\]]+\]\[[^\]]+\]\[[^\]]+\]\[([-\d.]+)/([-\d.]+)/([-\d.]+)/1\]\s*\r?\n"
        r"Object\.isOvergrowth\s+\d+\s*\r?\n?",
    )

    def _filter_tree(m: re.Match) -> str:
        nonlocal pruned
        tx, tz = float(m.group(1)), float(m.group(3))
        gx, gz = int(math.floor(tx / cell)), int(math.floor(tz / cell))
        for x0, z0, x1, z1, hc2 in grid.get((gx, gz), ()):
            dx, dz = x1 - x0, z1 - z0
            l2 = dx * dx + dz * dz
            if l2 < 1e-9:
                d2 = (tx - x0) ** 2 + (tz - z0) ** 2
            else:
                t = max(0.0, min(1.0, ((tx - x0) * dx + (tz - z0) * dz) / l2))
                qx, qz = x0 + t * dx, z0 + t * dz
                d2 = (tx - qx) ** 2 + (tz - qz) ** 2
            if d2 < hc2:
                pruned += 1
                return ""
        return m.group(0)

    return block_re.sub(_filter_tree, og_text), pruned


def extract_rail_siding_spots(
    roads: list[tuple[str, list[tuple[float, float]], bool]],
    hp_m: np.ndarray,
    count: int = 4,
    min_spacing: float = 14.0,
) -> list[tuple[float, float, float]]:
    """Pick well-spaced (x, z, yaw_deg) spots along the Papirnica Vevce OSM rail spur."""
    sh = make_height_sampler(hp_m)
    candidates: list[tuple[float, float, float]] = []
    for surf, pts, _ in roads:
        if surf != "railroad":
            continue
        dense = _resample_polyline(pts, step=4.0)
        for i in range(1, len(dense) - 1):
            x, z = dense[i]
            if not (-220.0 <= x <= -85.0 and 200.0 <= z <= 470.0):
                continue
            if sh(x, z) < SEA_WATER_LEVEL + 1.0:
                continue
            dx = dense[i + 1][0] - dense[i - 1][0]
            dz = dense[i + 1][1] - dense[i - 1][1]
            if math.hypot(dx, dz) < 1e-3:
                continue
            yaw = math.degrees(math.atan2(dx, dz))
            candidates.append((x, z, yaw))

    chosen: list[tuple[float, float, float]] = []
    for x, z, yaw in candidates:
        if all(math.hypot(x - cx, z - cz) >= min_spacing for cx, cz, _ in chosen):
            chosen.append((x, z, yaw))
            if len(chosen) >= count:
                break
    return chosen
