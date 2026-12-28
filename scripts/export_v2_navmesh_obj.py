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

    # Add explicit walkable/drivable bridge deck strips across all 3 Ljubljanica bridges,
    # stitched strictly to unused riverbank BOUNDARY edges (100% manifold, 0 non-manifold edges)
    # with strictly upward (+Y) triangle normals so BF2Editor outputs 1 clean island.
    from collections import defaultdict
    terrain_edge_counts = defaultdict(int)
    for a, b, c in faces:
        for u, v in ((a, b), (b, c), (c, a)):
            terrain_edge_counts[(min(u, v), max(u, v))] += 1
    boundary_edges = [e for e, cnt in terrain_edge_counts.items() if cnt == 1]
    used_boundary_edges = set()

    def _add_face_up(a: int, b: int, c: int):
        if len({a, b, c}) != 3:
            return
        ax, _, az = verts[a - 1]
        bx, _, bz = verts[b - 1]
        cx, _, cz = verts[c - 1]
        # Y component of (b - a) x (c - a)
        ny = (bz - az) * (cx - ax) - (bx - ax) * (cz - az)
        if ny < 0.0:
            faces.append((a, c, b))
        elif ny > 0.0:
            faces.append((a, b, c))

    for bname, bcx, bcz, byaw, by_road, b_half, b_hw in LJUBLJANICA_BRIDGES:
        rad = math.radians(byaw)
        ux, uz = math.sin(rad), math.cos(rad)
        vx, vz = math.cos(rad), -math.sin(rad)

        def pick_boundary_edge(sign: float) -> tuple[int, int]:
            tx = bcx + sign * (b_half + 6.0) * ux
            tz = bcz + sign * (b_half + 6.0) * uz
            best = None
            for e in boundary_edges:
                if e in used_boundary_edges:
                    continue
                u, v = e
                ux1, _, uz1 = verts[u - 1]
                vx1, _, vz1 = verts[v - 1]
                mx, mz = 0.5 * (ux1 + vx1), 0.5 * (uz1 + vz1)
                d2 = (mx - tx) ** 2 + (mz - tz) ** 2
                if best is None or d2 < best[0]:
                    best = (d2, e)
            if best is None:
                raise RuntimeError(f"No unused boundary edge near ({tx:.1f}, {tz:.1f}) for {bname}")
            e = best[1]
            used_boundary_edges.add(e)
            u, v = e
            ux1, _, uz1 = verts[u - 1]
            vx1, _, vz1 = verts[v - 1]
            dot = (vx1 - ux1) * vx + (vz1 - uz1) * vz
            return (u, v) if dot >= 0.0 else (v, u)

        v0_l, v0_r = pick_boundary_edge(-1.0)
        v1_l, v1_r = pick_boundary_edge(+1.0)

        # Deck segment endpoints (at +/- b_half), connected to bank boundary edges
        n_seg = 6
        ring = [(v0_l, v0_r)]
        for i in range(n_seg + 1):
            t = -b_half + (2.0 * b_half) * (i / n_seg)
            cx, cz = bcx + t * ux, bcz + t * uz
            wy = by_road + 0.15
            verts.append((cx - b_hw * vx, wy, cz - b_hw * vz))
            v_l = len(verts)
            verts.append((cx + b_hw * vx, wy, cz + b_hw * vz))
            v_r = len(verts)
            ring.append((v_l, v_r))
        ring.append((v1_l, v1_r))

        for i in range(len(ring) - 1):
            a0, b0 = ring[i]
            a1, b1 = ring[i + 1]
            _add_face_up(a0, b1, a1)
            _add_face_up(a0, b0, b1)

    # Keep only the single largest EDGE-connected component (BF2 AIDLL requires numIslands < 2)
    from collections import defaultdict
    edge_to_faces = defaultdict(list)
    for fi, (a, b, c) in enumerate(faces):
        for u, v in ((a, b), (b, c), (c, a)):
            edge_to_faces[(min(u, v), max(u, v))].append(fi)
    parent = list(range(len(faces)))
    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def _union(a: int, b: int):
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[ra] = rb
    for flist in edge_to_faces.values():
        first = flist[0]
        for other in flist[1:]:
            _union(first, other)
    comp_sizes = {}
    for fi in range(len(faces)):
        r = _find(fi)
        comp_sizes[r] = comp_sizes.get(r, 0) + 1
    main_root = max(comp_sizes, key=comp_sizes.get)
    kept_faces = [f for fi, f in enumerate(faces) if _find(fi) == main_root]
    used_verts = sorted({idx for f in kept_faces for idx in f})
    remap = {old: new for new, old in enumerate(used_verts, start=1)}
    verts = [verts[old - 1] for old in used_verts]
    faces = [(remap[a], remap[b], remap[c]) for a, b, c in kept_faces]

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    mtl_path = os.path.join(os.path.dirname(out_path), "materials.mtl")
    with open(mtl_path, "w") as fm:
        fm.write(
            "newmtl ground\n"
            "Ka 0.0000 0.1986 0.0000\n"
            "Kd 0.0166 0.5922 0.0000\n"
            "illum 1\n\n"
            "newmtl ladder\n"
            "Ka 0.1986 0.1986 0.1986\n"
            "Kd 0.5922 0.5922 0.5922\n"
            "illum 1\n\n"
            "newmtl water\n"
            "Ka 0.3200 0.3200 0.0000\n"
            "Kd 0.9400 0.9400 0.1410\n"
            "illum 1\n\n"
            "newmtl deepwater\n"
            "Ka 0.0000 0.0000 0.3200\n"
            "Kd 0.0000 0.0000 0.9400\n"
            "illum 1\n"
        )

    with open(out_path, "w") as f:
        f.write("# BF2 GTSData Navmesh OBJ for slovenia_golovec_v2\n")
        f.write("mtllib materials.mtl\n")
        f.write("g ground\n")
        f.write("usemtl ground\n")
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
        hp_m, obstacles, step_px=8, max_slope_deg=26.0, obs_pad_m=3.0,
        out_path=os.path.join(OUT_DIR, "vehicle.obj"),
    )
    print(f"Exported infantry.obj ({inf_v} verts, {inf_f} tris) and vehicle.obj ({veh_v} verts, {veh_f} tris)")


if __name__ == "__main__":
    main()
