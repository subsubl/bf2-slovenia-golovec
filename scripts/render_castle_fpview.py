#!/usr/bin/env python3
"""
Exact 3D First-Person View (FPView) & Grounding Audit at Grad Fuzine Castle.

Parses real BF2 v10 `.collisionmesh` triangle geometry straight from mounted BF2/FH2
archives, real `HeightmapPrimary.raw`, `Colormaps/tx*.dds`, and `StaticObjects.con`
from `slovenia_golovec_ww2_day/server.zip`, prints a centimeter-precision grounding
table, and renders two standing-soldier eye-level (+1.75m) perspective z-buffer views.
"""

import io
import math
import os
import re
import struct
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRV_ZIP = os.path.join(WS, "levels", "slovenia_golovec_ww2_day", "server.zip")
CLI_ZIP = os.path.join(WS, "levels", "slovenia_golovec_ww2_day", "client.zip")
OUT_DIR = os.path.join(WS, "docs", "screenshots")
ARCHIVES = [
    "/media/ator/Tera/Bf2/FH2_Standalone/mods/fh2/objects_statics_server.zip",
    "/media/ator/Tera/Bf2/Battlefield 2/mods/bf2/Objects_server.zip",
]
WATER_Y = 269.50
CENTER_X, CENTER_Z = -230.0, 560.0


def parse_collisionmesh_col0(data: bytes) -> tuple[np.ndarray, np.ndarray]:
    """Parse BF2 v10 collisionmesh geometry col 0 -> (verts Nx3 float32, tris Mx3 int32)."""
    off = 0
    _, ver, ngeom = struct.unpack_from("<III", data, off)
    off += 12
    if ver not in (9, 10) or ngeom < 1:
        raise ValueError(f"Unsupported collisionmesh version={ver} ngeom={ngeom}")
    nsub, = struct.unpack_from("<I", data, off)
    off += 4
    if nsub < 1:
        return np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.int32)
    ncol, = struct.unpack_from("<I", data, off)
    off += 4
    if ncol < 1:
        return np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.int32)
    # col 0
    _, nfaces = struct.unpack_from("<II", data, off)
    off += 8
    faces_raw = np.frombuffer(data, dtype=np.uint16, count=nfaces * 4, offset=off).reshape(nfaces, 4)
    tris = faces_raw[:, :3].astype(np.int32)
    off += nfaces * 8
    nverts, = struct.unpack_from("<I", data, off)
    off += 4
    verts = np.frombuffer(data, dtype=np.float32, count=nverts * 3, offset=off).reshape(nverts, 3).copy()
    return verts, tris


def load_colormap_mosaic(cli_zip: str) -> np.ndarray:
    """Assemble 2048x2048 overview mosaic from Colormaps/tx{rr}_{cc}.dds (8x8 patches of 256px)."""
    with zipfile.ZipFile(cli_zip, "r") as z:
        tile_names = [n for n in z.namelist() if re.match(r"colormaps/tx\d{2}x\d{2}\.dds$", n.lower())]
        if not tile_names:
            return np.full((512, 512, 3), [96, 128, 76], dtype=np.uint8)
        mosaic = np.zeros((1024, 1024, 3), dtype=np.uint8)
        for tn in tile_names:
            m = re.search(r"tx(\d{2})x(\d{2})\.dds$", tn.lower())
            r, c = int(m.group(1)), int(m.group(2))
            if r < 8 and c < 8:
                im = Image.open(io.BytesIO(z.read(tn))).convert("RGB").resize((128, 128), Image.Resampling.BILINEAR)
                mosaic[r * 128:(r + 1) * 128, c * 128:(c + 1) * 128] = np.array(im)
        return mosaic


def material_color(tpl: str) -> tuple[int, int, int]:
    tl = tpl.lower()
    if "chateaux" in tl:
        return (218, 206, 178)
    if "crete_castle" in tl:
        return (188, 172, 144)
    if "bunker" in tl:
        return (148, 146, 138)
    if "stonebridge" in tl:
        return (162, 152, 136)
    if "dam_ironbridge" in tl:
        return (92, 98, 104)
    if "powerstation" in tl:
        return (138, 142, 132)
    if "factory" in tl:
        return (162, 156, 146)
    if "house" in tl:
        return (198, 184, 158)
    if "brickwall" in tl or "stonefence" in tl:
        return (164, 118, 96)
    if "sandbg" in tl:
        return (182, 166, 128)
    if "hedgehog" in tl or "gate_boom" in tl:
        return (84, 86, 88)
    if "barbed" in tl:
        return (110, 96, 76)
    if "dock" in tl:
        return (132, 98, 66)
    if "rock" in tl:
        return (122, 120, 114)
    if "crate" in tl or "pallet" in tl:
        return (160, 124, 78)
    if "minesignal" in tl:
        return (218, 194, 58)
    return (168, 164, 154)


def transform_mesh(verts: np.ndarray, x: float, y: float, z: float, yaw_deg: float) -> np.ndarray:
    """Apply BF2 Y-up yaw rotation and translation."""
    rad = math.radians(yaw_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    out = np.empty_like(verts)
    out[:, 0] = verts[:, 0] * ca + verts[:, 2] * sa + x
    out[:, 1] = verts[:, 1] + y
    out[:, 2] = -verts[:, 0] * sa + verts[:, 2] * ca + z
    return out


def render_fp_view(
    cam_pos: tuple[float, float, float],
    look_at: tuple[float, float, float],
    all_tris: list[tuple[np.ndarray, tuple[int, int, int], bool]],
    width: int = 960,
    height: int = 540,
    fov_deg: float = 68.0,
    title: str = "",
    subtitle: str = "",
) -> Image.Image:
    """Vectorized z-buffer perspective rasterizer with sky gradient, fog, and sun shading."""
    cx, cy, cz = cam_pos
    tx, ty, tz = look_at
    fwd = np.array([tx - cx, ty - cy, tz - cz], dtype=np.float32)
    fwd /= np.linalg.norm(fwd)
    world_up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    right = np.cross(fwd, world_up)
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)

    f = (width * 0.5) / math.tan(math.radians(fov_deg * 0.5))
    cam_o = np.array([cx, cy, cz], dtype=np.float32)
    sun_dir = np.array([0.45, 0.75, 0.48], dtype=np.float32)
    sun_dir /= np.linalg.norm(sun_dir)

    # Sky gradient background
    ys_bg = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    sky_top = np.array([104.0, 148.0, 206.0], dtype=np.float32)
    sky_hor = np.array([194.0, 212.0, 228.0], dtype=np.float32)
    t_sky = np.clip(ys_bg * 1.65, 0.0, 1.0)
    img = (sky_top * (1.0 - t_sky) + sky_hor * t_sky)
    img = np.broadcast_to(img[:, None, :], (height, width, 3)).copy()
    zbuf = np.full((height, width), 1e9, dtype=np.float32)
    fog_col = np.array([186.0, 204.0, 218.0], dtype=np.float32)

    near = 0.6
    # Flatten all triangles with camera-space culling
    for tri_pts, base_rgb, is_terrain in all_tris:
        rel = tri_pts - cam_o[None, None, :]  # (M, 3, 3)
        vx = rel @ right
        vy = rel @ up
        vz = rel @ fwd
        # Simple near-plane reject
        if vz.shape[0] == 0:
            continue
        keep = (vz[:, 0] > near) & (vz[:, 1] > near) & (vz[:, 2] > near) & (vz.min(axis=1) < 380.0)
        if not np.any(keep):
            continue
        tri_w = tri_pts[keep]
        vx, vy, vz = vx[keep], vy[keep], vz[keep]

        # World-space face normal for directional sun lighting
        e1 = tri_w[:, 1] - tri_w[:, 0]
        e2 = tri_w[:, 2] - tri_w[:, 0]
        n = np.cross(e1, e2)
        nlen = np.linalg.norm(n, axis=1, keepdims=True)
        n = np.where(nlen > 1e-6, n / np.maximum(nlen, 1e-6), np.array([0.0, 1.0, 0.0]))
        ndotl = np.abs(n @ sun_dir) if not is_terrain else np.clip(n @ sun_dir, 0.0, 1.0)
        shade = 0.42 + 0.58 * ndotl

        # Project to screen
        sx = (width * 0.5) + (vx / vz) * f
        sy = (height * 0.5) - (vy / vz) * f

        # Base color (per-triangle or constant)
        if isinstance(base_rgb, np.ndarray):
            cols = base_rgb[keep].astype(np.float32)
        else:
            cols = np.full((tri_w.shape[0], 3), base_rgb, dtype=np.float32)
        cols = np.clip(cols * shade[:, None], 0.0, 255.0)
        dist_m = vz.mean(axis=1)
        fog_t = np.clip((dist_m - 120.0) / 360.0, 0.0, 0.65)[:, None]
        cols = cols * (1.0 - fog_t) + fog_col * fog_t

        # Sort back-to-front isn't needed with z-buffer; rasterize each triangle tightly
        for i in range(tri_w.shape[0]):
            x0, x1, x2 = sx[i, 0], sx[i, 1], sx[i, 2]
            y0, y1, y2 = sy[i, 0], sy[i, 1], sy[i, 2]
            minx = max(0, int(math.floor(min(x0, x1, x2))))
            maxx = min(width - 1, int(math.ceil(max(x0, x1, x2))))
            miny = max(0, int(math.floor(min(y0, y1, y2))))
            maxy = min(height - 1, int(math.ceil(max(y0, y1, y2))))
            if minx > maxx or miny > maxy:
                continue
            area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
            if abs(area) < 0.25:
                continue
            inv_area = 1.0 / area
            px = np.arange(minx, maxx + 1, dtype=np.float32)[None, :]
            py = np.arange(miny, maxy + 1, dtype=np.float32)[:, None]
            w0 = ((x1 - px) * (y2 - py) - (x2 - px) * (y1 - py)) * inv_area
            w1 = ((x2 - px) * (y0 - py) - (x0 - px) * (y2 - py)) * inv_area
            w2 = 1.0 - w0 - w1
            inside = (w0 >= 0.0) & (w1 >= 0.0) & (w2 >= 0.0)
            if not np.any(inside):
                continue
            # Perspective-correct depth
            inv_z = w0 / vz[i, 0] + w1 / vz[i, 1] + w2 / vz[i, 2]
            z = np.where(inv_z > 1e-6, 1.0 / np.maximum(inv_z, 1e-6), 1e9)
            z_sub = zbuf[miny:maxy + 1, minx:maxx + 1]
            mask = inside & (z < z_sub)
            if np.any(mask):
                z_sub[mask] = z[mask]
                img[miny:maxy + 1, minx:maxx + 1][mask] = cols[i]

    out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")
    dr = ImageDraw.Draw(out, "RGBA")
    try:
        font_b = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 15)
        font_s = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 11)
    except Exception:
        font_b = font_s = ImageFont.load_default()
    if title:
        dr.rectangle([0, 0, width, 46], fill=(12, 16, 22, 190))
        dr.text((14, 7), title, fill=(244, 238, 218, 255), font=font_b)
        dr.text((14, 26), subtitle, fill=(195, 206, 214, 255), font=font_s)
    # Subtle FP eye-level crosshair
    mx, my = width // 2, height // 2
    dr.line([mx - 9, my, mx - 3, my], fill=(255, 255, 255, 180), width=1)
    dr.line([mx + 3, my, mx + 9, my], fill=(255, 255, 255, 180), width=1)
    dr.line([mx, my - 9, mx, my - 3], fill=(255, 255, 255, 180), width=1)
    dr.line([mx, my + 3, mx, my + 9], fill=(255, 255, 255, 180), width=1)
    return out


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    with zipfile.ZipFile(SRV_ZIP, "r") as z:
        hp = np.frombuffer(z.read("HeightmapPrimary.raw"), dtype=np.uint16).reshape(1025, 1025) * 0.01
        so = z.read("StaticObjects.con").decode("latin1")

    def sample_h(wx: float, wz: float) -> float:
        fx = np.clip((wx + 1024.0) / 2.0, 0.0, 1024.0)
        fz = np.clip((wz + 1024.0) / 2.0, 0.0, 1024.0)
        c0 = min(int(fx), 1023)
        r0 = min(int(fz), 1023)
        tx, tz = fx - c0, fz - r0
        return float(
            hp[r0, c0] * (1 - tx) * (1 - tz)
            + hp[r0, c0 + 1] * tx * (1 - tz)
            + hp[r0 + 1, c0] * (1 - tx) * tz
            + hp[r0 + 1, c0 + 1] * tx * tz
        )

    # Index .collisionmesh files across mounted archives
    mesh_index = {}
    zips = [zipfile.ZipFile(p, "r") for p in ARCHIVES if os.path.isfile(p)]
    for zi, z in enumerate(zips):
        for n in z.namelist():
            if n.lower().endswith(".collisionmesh"):
                key = os.path.basename(n)[:-14].lower()
                if key not in mesh_index:
                    mesh_index[key] = (zi, n)

    parsed_meshes = {}
    objs_near = []
    for m in re.finditer(
        r"Object\.create\s+(\S+)\s*\nObject\.absolutePosition\s+([-\d.]+)/([-\d.]+)/([-\d.]+)\s*\nObject\.rotation\s+([-\d.]+)/",
        so,
    ):
        tpl, xs, ys, zs, yaws = m.group(1), float(m.group(2)), float(m.group(3)), float(m.group(4)), float(m.group(5))
        if math.hypot(xs - CENTER_X, zs - CENTER_Z) <= 170.0:
            objs_near.append((tpl, xs, ys, zs, yaws))

    print(f"Found {len(objs_near)} static objects within 170m of Grad Fuzine ({CENTER_X}, {CENTER_Z})")
    print(f"\n{'Template':26s} {'(X, Z)':>16s} {'ObjY':>7s} {'MinY':>7s} {'BaseY':>7s} {'TerrY':>7s} {'Gap':>7s}  Status")
    print("-" * 102)

    all_tris = []
    flagged = 0
    for tpl, ox, oy, oz, oyaw in objs_near:
        tl = tpl.lower()
        if tl not in parsed_meshes:
            if tl in mesh_index:
                zi, mn = mesh_index[tl]
                try:
                    parsed_meshes[tl] = parse_collisionmesh_col0(zips[zi].read(mn))
                except Exception as e:
                    print(f"  [WARN] Failed to parse {tpl}: {e}")
                    parsed_meshes[tl] = None
            else:
                parsed_meshes[tl] = None
        pm = parsed_meshes[tl]
        if pm is None or len(pm[0]) == 0:
            continue
        verts, tris = pm
        wv = transform_mesh(verts, ox, oy, oz, oyaw)
        min_y = float(verts[:, 1].min())
        base_y = oy + min_y
        terr_y = sample_h(ox, oz)
        gap = base_y - terr_y

        d_castle = math.hypot(ox - CENTER_X, oz - CENTER_Z)
        if d_castle <= 95.0:
            status = "OK"
            if gap > 0.45 and "bridge" not in tl and "dock" not in tl and "rock" not in tl:
                status = "FLOATING"
                flagged += 1
            elif gap < -2.2 and "bridge" not in tl and "rock" not in tl and "dock" not in tl:
                status = "SUNK"
                flagged += 1
            print(f"{tpl:26s} ({ox:6.1f},{oz:6.1f}) {oy:7.2f} {min_y:7.2f} {base_y:7.2f} {terr_y:7.2f} {gap:+7.2f}  {status}")

        tri_pts = wv[tris]
        all_tris.append((tri_pts, material_color(tpl), False))

    print(f"\nTotal flagged within 95m of Grad Fuzine: {flagged}")

    # Build terrain & water mesh patch around Grad Fuzine (-430..-20, 360..760)
    cmap = load_colormap_mosaic(CLI_ZIP)
    step = 2  # 4m terrain grid for crisp fast z-buffer
    r_start = max(0, int((360.0 + 1024.0) / 2.0))
    r_end = min(1024, int((760.0 + 1024.0) / 2.0))
    c_start = max(0, int((-430.0 + 1024.0) / 2.0))
    c_end = min(1024, int((-20.0 + 1024.0) / 2.0))
    rs = np.arange(r_start, r_end, step)
    cs = np.arange(c_start, c_end, step)
    rr, cc = np.meshgrid(rs, cs, indexing="ij")
    xx = cc * 2.0 - 1024.0
    zz = rr * 2.0 - 1024.0
    yy = hp[rr, cc]

    nr, nc = yy.shape
    t_pts = []
    t_cols = []
    for r in range(nr - 1):
        for c in range(nc - 1):
            p00 = [xx[r, c], yy[r, c], zz[r, c]]
            p10 = [xx[r, c + 1], yy[r, c + 1], zz[r, c + 1]]
            p01 = [xx[r + 1, c], yy[r + 1, c], zz[r + 1, c]]
            p11 = [xx[r + 1, c + 1], yy[r + 1, c + 1], zz[r + 1, c + 1]]
            # Color from real colormap mosaic
            mr = min(1023, int((zz[r, c] + 1024.0) / 2048.0 * 1024.0))
            mc = min(1023, int((xx[r, c] + 1024.0) / 2048.0 * 1024.0))
            col = cmap[mr, mc]
            t_pts.append([p00, p01, p11])
            t_pts.append([p00, p11, p10])
            t_cols.append(col)
            t_cols.append(col)
    all_tris.insert(0, (np.array(t_pts, dtype=np.float32), np.array(t_cols, dtype=np.uint8), True))

    # Flat Ljubljanica water plane at 269.50m
    w_tri = np.array([
        [[-430.0, WATER_Y, 360.0], [-430.0, WATER_Y, 760.0], [-20.0, WATER_Y, 760.0]],
        [[-430.0, WATER_Y, 360.0], [-20.0, WATER_Y, 760.0], [-20.0, WATER_Y, 360.0]],
    ], dtype=np.float32)
    all_tris.insert(1, (w_tri, (46, 98, 122), True))

    # View 1: Standing soldier eye-level (+1.75m) near CP5 looking across Fuzine_Castle_Bridge at Grad Fuzine
    c1 = (-196.0, sample_h(-196.0, 558.0) + 1.75, 558.0)
    l1 = (-272.0, 274.5, 568.0)
    im1 = render_fp_view(
        c1, l1, all_tris,
        title="FPView 1 — Approaching Grad Fuzine Castle (Eye-Level +1.75m)",
        subtitle=f"Camera ({c1[0]:.1f}, {c1[1]:.2f}, {c1[2]:.1f}) -> Fuzine_Castle_Bridge, Castle Buildings, Weir  |  Real BF2 .collisionmesh Geometry",
    )
    p1 = os.path.join(OUT_DIR, "fp_castle_approach.png")
    im1.save(p1)

    # View 2: Standing soldier eye-level (+1.75m) on castle bank looking back across bridge & bunker
    c2 = (-258.0, sample_h(-258.0, 580.0) + 1.75, 580.0)
    l2 = (-182.0, 275.0, 542.0)
    im2 = render_fp_view(
        c2, l2, all_tris,
        title="FPView 2 — From Grad Fuzine Bank Looking Back Across Bridge (Eye-Level +1.75m)",
        subtitle=f"Camera ({c2[0]:.1f}, {c2[1]:.2f}, {c2[2]:.1f}) -> Bridge, Sandbags, CP5 Bunker & Vevce  |  Real BF2 .collisionmesh Geometry",
    )
    p2 = os.path.join(OUT_DIR, "fp_castle_courtyard.png")
    im2.save(p2)

    print(f"\nSaved:\n  {p1}\n  {p2}")
    for z in zips:
        z.close()


if __name__ == "__main__":
    main()
