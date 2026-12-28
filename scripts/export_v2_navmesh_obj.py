#!/usr/bin/env python3
"""
Export clean Wavefront OBJ walkable/drivable navmeshes (`infantry.obj` and `vehicle.obj`)
for Slovenia Golovec V2 from `HeightmapPrimary.raw`, `StaticObjects.con`, and the 3
Ljubljanica bridges.

Place the generated `GTSData/output/{infantry,vehicle}.obj` inside your BF2 Editor level
folder and run `GTSData/build_navmesh_bf2.bat` (or `navmesh.exe -dir <level> -cmd compile`)
to bake the binary `AIPathFinding/{Infantry,Vehicle}.{qtr,clb}` quadtree files for bots.
"""
import math
import os
import re
import zipfile
import numpy as np

WORKSPACE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEVEL_DIR = os.path.join(WORKSPACE_DIR, "levels", "slovenia_golovec_v2")
SRV_ZIP = os.path.join(LEVEL_DIR, "server.zip")
OUT_DIR = os.path.join(LEVEL_DIR, "GTSData", "output")

SEA_WATER_LEVEL = 269.50
COMBAT_HALF = 950.0

LJUBLJANICA_BRIDGES = [
    ("Fuzine_Castle_Bridge", -232.0, 576.8, 116.0, 272.50, 20.0, 5.0),
    ("Vevce_Bridge", -97.4, 591.0, 6.8, 273.60, 28.0, 5.5),
    ("Zadvor_Vevce_South_Bridge", 358.0, -72.0, 12.0, 272.30, 29.0, 5.0),
]


def build_navmesh_obj(
    hp_m: np.ndarray,
    obstacles: list[tuple[float, float, float]],
    step_px: int,
    max_slope_deg: float,
    obs_pad_m: float,
    out_path: str,
):
    """Build a triangulated OBJ navmesh on a regular `step_px * 2 m` grid + bridge decks."""
    ny_g = (1024 // step_px) + 1
    nx_g = (1024 // step_px) + 1
    cell_m = step_px * 2.0

    blocked = np.zeros((ny_g, nx_g), dtype=bool)
    ys = np.arange(ny_g) * cell_m - 1024.0
    xs = np.arange(nx_g) * cell_m - 1024.0
    xx, zz = np.meshgrid(xs, ys)

    sub_h = hp_m[::step_px, ::step_px]
    # Trim if 1024 is not evenly divisible by step_px (e.g., step_px=6 -> 171 samples)
    if sub_h.shape != (ny_g, nx_g):
        r_idx = np.clip((np.arange(ny_g) * step_px), 0, 1024)
        c_idx = np.clip((np.arange(nx_g) * step_px), 0, 1024)
        sub_h = hp_m[np.ix_(r_idx, c_idx)]

    blocked |= (np.abs(xx) > COMBAT_HALF) | (np.abs(zz) > COMBAT_HALF)
    blocked |= sub_h <= (SEA_WATER_LEVEL + 0.25)

    dhx = np.abs(np.gradient(sub_h, cell_m, axis=1))
    dhz = np.abs(np.gradient(sub_h, cell_m, axis=0))
    slope = np.degrees(np.arctan(np.hypot(dhx, dhz)))
    blocked |= slope > max_slope_deg

    for ox, oz, orad in obstacles:
        r_tot = orad + obs_pad_m
        c0 = max(0, int((ox - r_tot + 1024.0) / cell_m))
        c1 = min(nx_g - 1, int((ox + r_tot + 1024.0) / cell_m) + 1)
        r0 = max(0, int((oz - r_tot + 1024.0) / cell_m))
        r1 = min(ny_g - 1, int((oz + r_tot + 1024.0) / cell_m) + 1)
        if r0 <= r1 and c0 <= c1:
            d2 = (xx[r0 : r1 + 1, c0 : c1 + 1] - ox) ** 2 + (zz[r0 : r1 + 1, c0 : c1 + 1] - oz) ** 2
            blocked[r0 : r1 + 1, c0 : c1 + 1] |= d2 <= r_tot * r_tot

    verts = []
    v_idx = np.full((ny_g, nx_g), -1, dtype=np.int32)
    faces = []

    def get_v(r: int, c: int) -> int:
        idx = v_idx[r, c]
        if idx < 0:
            verts.append((xs[c], float(sub_h[r, c]) + 0.15, ys[r]))
            idx = len(verts)
            v_idx[r, c] = idx
        return idx

    for r in range(ny_g - 1):
        for c in range(nx_g - 1):
            if blocked[r, c] or blocked[r + 1, c] or blocked[r, c + 1] or blocked[r + 1, c + 1]:
                continue
            v00 = get_v(r, c)
            v10 = get_v(r, c + 1)
            v01 = get_v(r + 1, c)
            v11 = get_v(r + 1, c + 1)
            faces.append((v00, v01, v11))
            faces.append((v00, v11, v10))

    # Add explicit walkable/drivable bridge deck strips across all 3 Ljubljanica bridges
    for _, bcx, bcz, byaw, by_road, b_half, b_hw in LJUBLJANICA_BRIDGES:
        rad = math.radians(byaw)
        ux, uz = math.sin(rad), math.cos(rad)
        vx, vz = math.cos(rad), -math.sin(rad)
        n_seg = 8
        ring = []
        for i in range(n_seg + 1):
            t = -b_half + (2.0 * b_half) * (i / n_seg)
            cx, cz = bcx + t * ux, bcz + t * uz
            verts.append((cx - b_hw * vx, by_road + 0.15, cz - b_hw * vz))
            v_l = len(verts)
            verts.append((cx + b_hw * vx, by_road + 0.15, cz + b_hw * vz))
            v_r = len(verts)
            ring.append((v_l, v_r))
        for i in range(n_seg):
            a0, b0 = ring[i]
            a1, b1 = ring[i + 1]
            faces.append((a0, a1, b1))
            faces.append((a0, b1, b0))

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        f.write("# BF2 GTSData Navmesh OBJ for slovenia_golovec_v2\n")
        f.write("g ground\n")
        for x, y, z in verts:
            f.write(f"v {x:.3f} {y:.3f} {z:.3f}\n")
        for a, b, c in faces:
            f.write(f"f {a} {b} {c}\n")
    return len(verts), len(faces)


def main():
    with zipfile.ZipFile(SRV_ZIP, "r") as z:
        hp_m = np.frombuffer(z.read("HeightmapPrimary.raw"), dtype=np.uint16).reshape(1025, 1025) * 0.01
        so = z.read("StaticObjects.con").decode("latin1")

    obstacles = []
    for m in re.finditer(
        r"Object\.create\s+(\S+)\s*\nObject\.absolutePosition\s+([-\d.]+)/([-\d.]+)/([-\d.]+)", so
    ):
        t, xs, _, zs = m.groups()
        tl = t.lower()
        if any(k in tl for k in ("factory", "lrgstrg")):
            obstacles.append((float(xs), float(zs), 14.0))
        elif any(k in tl for k in ("house", "office", "construct", "powerstation", "silo", "shed", "gatehouse")):
            obstacles.append((float(xs), float(zs), 7.0))

    inf_v, inf_f = build_navmesh_obj(
        hp_m, obstacles, step_px=4, max_slope_deg=38.0, obs_pad_m=1.0,
        out_path=os.path.join(OUT_DIR, "infantry.obj"),
    )
    veh_v, veh_f = build_navmesh_obj(
        hp_m, obstacles, step_px=6, max_slope_deg=26.0, obs_pad_m=3.0,
        out_path=os.path.join(OUT_DIR, "vehicle.obj"),
    )
    print(f"Exported infantry.obj ({inf_v} verts, {inf_f} tris) and vehicle.obj ({veh_v} verts, {veh_f} tris)")


if __name__ == "__main__":
    main()
