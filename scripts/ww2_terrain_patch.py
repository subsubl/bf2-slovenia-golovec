#!/usr/bin/env python3
"""
Patch WWII May 1945 Ljubljana terrain (`HeightmapPrimary.raw`, `HeightmapPrimary.mat`,
`terraindata.raw`) and synthesize clean 1945 `Colormaps` / `Detailmaps` / `groundhemi.dds`
/ `Hud/Minimap/ingameMap.dds` with:
  - Zero holes at all 3 Ljubljanica bridge approaches (synced in BOTH physics heightmap
    AND `terraindata.raw` 64-patch vertex buffers + 5,461 quadtree bounding boxes).
  - ZERO modern painted asphalt bands or dashed yellow street centerlines.
  - Soft natural earthen/gravel/stone verges underneath real 3D FH2 `CompiledRoads` meshes.
"""

import io
import math
import os
import struct
import zipfile

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt, gaussian_filter

from compile_slovenia_golovec_v2 import compute_lod_delta, make_dxt1_dds, make_dxt5_dds
from ww2_engine_roads import SEA_WATER_LEVEL, SURFACE_SPECS, WW2_BRIDGES


def _rasterize_road_masks(roads: list[tuple[str, list[tuple[float, float]], bool]]):
    """Rasterize 1945 road corridors at 1025px (physics mat) and 4096px (verge blend)."""
    im_1025 = Image.new("L", (1025, 1025), 0)
    d1 = ImageDraw.Draw(im_1025)

    im_4k_asph = Image.new("L", (4096, 4096), 0)
    da = ImageDraw.Draw(im_4k_asph)
    im_4k_cob = Image.new("L", (4096, 4096), 0)
    dc = ImageDraw.Draw(im_4k_cob)
    im_4k_dirt = Image.new("L", (4096, 4096), 0)
    dd = ImageDraw.Draw(im_4k_dirt)

    for surf, pts, _ in roads:
        _, width, _ = SURFACE_SPECS[surf]
        pts_1k = [((x + 1024.0) * 0.5, (z + 1024.0) * 0.5) for x, z in pts]
        w_1k = max(2, int(round(width * 0.5)) + 1)
        d1.line(pts_1k, fill=1, width=w_1k)

        pts_4k = [((x + 1024.0) * 2.0, (z + 1024.0) * 2.0) for x, z in pts]
        w_4k = max(4, int(round((width + 1.6) * 2.0)))
        if surf == "asphalt_1945":
            da.line(pts_4k, fill=255, width=w_4k)
        elif surf in ("cobble_wide", "cobble"):
            dc.line(pts_4k, fill=255, width=w_4k)
        else:
            dd.line(pts_4k, fill=255, width=w_4k)

    # Also mark bridge decks/causeways as road physics material 4
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        p0 = (b.cx - (b.deck_half + 12.0) * ux, b.cz - (b.deck_half + 12.0) * uz)
        p1 = (b.cx + (b.deck_half + 12.0) * ux, b.cz + (b.deck_half + 12.0) * uz)
        d1.line([((p0[0] + 1024.0) * 0.5, (p0[1] + 1024.0) * 0.5), ((p1[0] + 1024.0) * 0.5, (p1[1] + 1024.0) * 0.5)], fill=1, width=max(4, int(round(b.half_w))))
        dc.line([((p0[0] + 1024.0) * 2.0, (p0[1] + 1024.0) * 2.0), ((p1[0] + 1024.0) * 2.0, (p1[1] + 1024.0) * 2.0)], fill=255, width=max(8, int(round(b.half_w * 4.0))))

    return (
        np.array(im_1025, dtype=bool),
        np.array(im_4k_asph, dtype=bool),
        np.array(im_4k_cob, dtype=bool),
        np.array(im_4k_dirt, dtype=bool),
    )


def _compute_normals(hp_m: np.ndarray):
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
    packed = np.stack([norm_b, norm_g, norm_r, norm_a], axis=-1)
    return nx, ny, nz, packed


def patch_terraindata_raw(
    v2_td_bytes: bytes,
    hp_u16: np.ndarray,
    hp_m: np.ndarray,
    packed_normals: np.ndarray,
    level_id_placeholder: str = "slovenia_golovec_v2",
) -> tuple[bytes, dict[tuple[int, int], set[int]]]:
    """Update all 64 terrain patches & 5,461 quadtree node bounding boxes in V2 `terraindata.raw`."""
    td = bytearray(v2_td_bytes)
    assert td.count(b"Levels/slovenia_golovec_v2/") == 4, "Expected 4 path refs in V2 terraindata.raw"

    # Compute exact shift from Dragon_Valley layout (always +24 bytes for slovenia_golovec_v2)
    shift = 24
    struct.pack_into("<ff", td, 0x0020, float(hp_m.max()), float(hp_m.min()))

    patch_active_lids: dict[tuple[int, int], set[int]] = {}
    pos = 782593 + shift
    for _ in range(64):
        px, pz, *_ = struct.unpack_from("<iiffffff", td, pos)
        ix, iz = px + 4, pz + 4
        H_raw = hp_u16[iz * 128 : iz * 128 + 129, ix * 128 : ix * 128 + 129].astype(np.float32)
        H_meters = H_raw * 0.01
        maxh, minh = float(H_meters.max()), float(H_meters.min())
        cx = float(px * 256.0 + 128.0)
        cy = 0.5 * (maxh + minh)
        cz = float(pz * 256.0 + 128.0)
        rad = float(np.sqrt(128.0**2 + 128.0**2 + (0.5 * (maxh - minh)) ** 2))

        struct.pack_into("<iiffffff", td, pos, px, pz, maxh, minh, cx, cy, cz, rad)
        pos += 32

        vbuf = np.frombuffer(td, dtype=np.uint8, count=16641 * 24, offset=pos).reshape(129, 129, 24)
        vbuf[:, :, 4:8] = H_raw.view(np.uint8).reshape(129, 129, 4)
        vbuf[:, :, 8:12] = compute_lod_delta(H_raw, 2).view(np.uint8).reshape(129, 129, 4)
        vbuf[:, :, 12:16] = compute_lod_delta(H_raw, 4).view(np.uint8).reshape(129, 129, 4)
        vbuf[:, :, 16:20] = 0
        vbuf[:, :, 20:24] = packed_normals[iz * 128 : iz * 128 + 129, ix * 128 : ix * 128 + 129]
        pos += 16641 * 24

        lids_here = set()
        while True:
            marker = struct.unpack_from("<i", td, pos)[0]
            pos += 4
            if marker == -1:
                break
            lid, bx, by, bz, brad, c1, c2, b4, c3 = struct.unpack_from("<iffffii4si", td, pos)
            lids_here.add(lid)
            struct.pack_into(
                "<iffffii4si", td, pos, lid, bx, cy, bz, max(float(brad), rad), c1, c2, b4, c3
            )
            pos += 36 + (c1 + c3 * 12) * 2
        patch_active_lids[(iz, ix)] = lids_here

    assert pos == 44019223 + shift, f"Unexpected patch end offset {pos} != {44019223 + shift}"

    # Skip 8 secondary patches (already computed in V2)
    for sp_idx in range(8):
        nv = 10693 if (sp_idx % 2 == 0) else 23107
        pos += 28 + nv * 16

    assert pos == 46182647 + shift
    assert struct.unpack_from("<i", td, pos)[0] == -1
    pos += 4
    num_qt_nodes = struct.unpack_from("<i", td, pos)[0]
    assert num_qt_nodes == 5461
    pos += 4
    for n_idx in range(num_qt_nodes):
        off = pos + n_idx * 44
        min_x, _, min_z, max_x, _, max_z = struct.unpack_from("<6f", td, off + 16)
        c0 = int(np.clip(round((min_x + 1024.0) / 2.0), 0, 1024))
        c1 = int(np.clip(round((max_x + 1024.0) / 2.0), 0, 1024))
        r0 = int(np.clip(round((min_z + 1024.0) / 2.0), 0, 1024))
        r1 = int(np.clip(round((max_z + 1024.0) / 2.0), 0, 1024))
        sub_h = hp_m[r0 : r1 + 1, c0 : c1 + 1]
        struct.pack_into(
            "<6f", td, off + 16, min_x, float(sub_h.min()), min_z, max_x, float(sub_h.max()), max_z
        )
    pos += num_qt_nodes * 44
    assert pos == len(td), f"Unexpected EOF {pos} != {len(td)}"

    return bytes(td), patch_active_lids


def build_ww2_terrain_assets(
    workspace: str,
    v2_cli_zip: str,
    v2_srv_zip: str,
    hp_m: np.ndarray,
    roads: list[tuple[str, list[tuple[float, float]], bool]],
) -> dict:
    """Build shared WWII heightmap, physics mat, terraindata.raw, clean 1945 Colormaps & Detailmaps."""
    hp_u16 = np.clip(np.round(hp_m * 100.0), 0, 65535).astype(np.uint16)
    hp_m_q = hp_u16.astype(np.float64) * 0.01

    road_1025, asph_4k, cob_4k, dirt_4k = _rasterize_road_masks(roads)
    nx, ny, nz, packed_normals = _compute_normals(hp_m_q)

    # HeightmapPrimary.mat (road=4, water=12, steep rock=2, grass/earth=5)
    mat = np.full((1025, 1025), 5, dtype=np.uint8)
    mat[ny < 0.86] = 2
    mat[road_1025] = 4
    mat[hp_m_q <= SEA_WATER_LEVEL + 0.5] = 12
    mat[1024, :] = 0
    mat[:, 1024] = 0

    # Sync binary terraindata.raw (keep `slovenia_golovec_v2` paths so build_variant patches per level_id)
    with zipfile.ZipFile(v2_cli_zip, "r") as zc:
        v2_td = zc.read("terraindata.raw")
        v2_mm_bytes = zc.read("Hud/Minimap/ingameMap.dds")
    td_bytes, patch_active_lids = patch_terraindata_raw(v2_td, hp_u16, hp_m_q, packed_normals)

    # Clean 1945 PR-style Colormap from blurred real orthophoto hues (ZERO painted asphalt / yellow lines!)
    dof025_path = os.path.join(workspace, "ColorMap_v2_DOF025.png")
    if os.path.isfile(dof025_path):
        cm_ortho_su = np.flipud(np.array(Image.open(dof025_path).convert("RGB"), dtype=np.uint8))
        cm_crop = np.array(Image.fromarray(cm_ortho_su).resize((2048, 2048), Image.Resampling.LANCZOS), dtype=np.uint8)
    else:
        cm_full = np.flipud(np.array(Image.open(os.path.join(workspace, "ColorMap_preview.png")).convert("RGB")))
        cm_crop = cm_full[2048 : 4096, 1204 : 3252]
        cm_ortho_su = np.array(Image.fromarray(cm_crop).resize((4096, 4096), Image.Resampling.BICUBIC), dtype=np.uint8)

    # Macro hue (wipes modern asphalt/roofs/cars/lane markings, keeps true Ljubljana valley greens/earths)
    cm_macro_2048 = gaussian_filter(cm_crop.astype(np.float32), sigma=(14.0, 14.0, 0.0))
    cm_macro_4k = np.array(
        Image.fromarray(np.clip(cm_macro_2048, 0, 255).astype(np.uint8)).resize((4096, 4096), Image.Resampling.BILINEAR),
        dtype=np.float32,
    )

    rng = np.random.default_rng(1945)
    n_macro = np.array(Image.fromarray(rng.integers(0, 256, (128, 128), dtype=np.uint8)).resize((4096, 4096), Image.Resampling.BICUBIC), dtype=np.float32) / 255.0 - 0.5
    n_mid = np.array(Image.fromarray(rng.integers(0, 256, (512, 512), dtype=np.uint8)).resize((4096, 4096), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0 - 0.5
    n_fine = rng.uniform(-0.5, 0.5, (4096, 4096)).astype(np.float32)
    noise_4k = (0.50 * n_macro + 0.35 * n_mid + 0.15 * n_fine)[:, :, None]

    # Sample V2's existing rock/leaf/river structure from Heightmap & nDMP
    ny_4k = np.array(Image.fromarray((ny[:1024, :1024] * 255.0).astype(np.uint8)).resize((4096, 4096), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    hp_4k = np.array(Image.fromarray(hp_m_q[:1024, :1024].astype(np.float32)).resize((4096, 4096), Image.Resampling.BILINEAR), dtype=np.float32)
    with zipfile.ZipFile(v2_srv_zip, "r") as zs:
        og_raw = np.frombuffer(zs.read("Overgrowth/Overgrowth.raw"), dtype=np.uint8).reshape(1025, 1025)
    # Overgrowth zones 1..3 correspond to shrubs/canopy/mature forest
    og_4k = np.array(Image.fromarray((og_raw[:1024, :1024] * 85).astype(np.uint8)).resize((4096, 4096), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0

    riv_4k = hp_4k <= (SEA_WATER_LEVEL + 0.05)
    dist_out_4k = distance_transform_edt(~riv_4k) * 0.5

    # Soft natural verge masks under our real 3D FH2 engine road meshes
    asph_soft = np.clip(gaussian_filter(asph_4k.astype(np.float32), 2.0), 0.0, 1.0)
    cob_soft = np.clip(gaussian_filter(cob_4k.astype(np.float32), 2.0), 0.0, 1.0)
    dirt_soft = np.clip(gaussian_filter(dirt_4k.astype(np.float32), 2.2), 0.0, 1.0)

    # Cobblestone industrial yard ONLY at real Papirnica Vevce complex (NOT Grad Fuzine!)
    yy2, xx2 = np.mgrid[0:2048, 0:2048]
    wx2 = xx2.astype(np.float32) - 1024.0
    wz2 = yy2.astype(np.float32) - 1024.0
    yard_2k = (
        (((wx2 - (-218.0)) ** 2 + (wz2 - 310.0) ** 2) <= 75.0**2)
        | (((wx2 - (-152.0)) ** 2 + (wz2 - 535.0) ** 2) <= 50.0**2)
    )
    yard_4k = np.kron(yard_2k, np.ones((2, 2), dtype=bool)) & ~riv_4k

    # 6-layer Detailmap weights (Layer 1: R=dirt, G=grass, B=rock | Layer 2: R=tarmac, G=cobble, B=leaf)
    # Keep tarmac ONLY under 1945 arterial roadbeds (`lebisey_mainroad`) as subtle verge blend
    w_tarmac = np.where(~riv_4k, asph_soft * 0.55, 0.0).astype(np.float32)
    w_cobble = np.where(~riv_4k, np.maximum(cob_soft * 0.72, yard_4k.astype(np.float32) * 0.78), 0.0).astype(np.float32)
    w_dirt = np.zeros((4096, 4096), dtype=np.float32)
    w_dirt = np.maximum(w_dirt, dirt_soft * 0.80)
    w_dirt = np.maximum(w_dirt, np.clip(asph_soft * 0.35 + cob_soft * 0.20, 0.0, 0.55))
    w_dirt[dist_out_4k <= 3.5] = np.maximum(w_dirt[dist_out_4k <= 3.5], 0.88)
    w_dirt[riv_4k] = 0.95

    w_rock = np.clip((0.92 - ny_4k) / 0.14, 0.0, 1.0)
    w_rock[asph_4k | cob_4k | dirt_4k] = 0.0

    w_leaf = np.clip((og_4k - 0.35) / 0.65, 0.0, 0.85)
    w_leaf[asph_4k | cob_4k | dirt_4k | riv_4k] = 0.0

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

    # Clean 1945 Colormap: natural grass/forest/rock + soft earthen/stone verges (ZERO painted asphalt or yellow lines!)
    grass_col = 0.60 * np.array([86.0, 106.0, 62.0]) + 0.40 * cm_macro_4k
    dirt_col = np.array([124.0, 110.0, 86.0])
    rock_col = np.array([116.0, 113.0, 105.0])
    leaf_col = np.array([62.0, 68.0, 44.0])
    cobble_col = np.array([112.0, 110.0, 104.0])
    asph_verge_col = np.array([104.0, 102.0, 96.0])

    cmf = (
        w_grass[:, :, None] * grass_col
        + w_dirt[:, :, None] * dirt_col
        + w_rock[:, :, None] * rock_col
        + w_leaf[:, :, None] * leaf_col
        + w_cobble[:, :, None] * cobble_col
        + w_tarmac[:, :, None] * asph_verge_col
    ) * (1.0 + 0.20 * noise_4k)
    cm_south_up = np.clip(cmf, 0, 205).astype(np.uint8)

    # Encode all 64 Colormaps & 128 Detailmaps once
    colormaps: dict[str, bytes] = {}
    detailmaps: dict[str, bytes] = {}
    for iz in range(8):
        for ix in range(8):
            r0, r1_i = iz * 512, (iz + 1) * 512
            c0, c1_i = ix * 512, (ix + 1) * 512
            colormaps[f"Colormaps/tx{ix:02d}x{iz:02d}.dds"] = make_dxt1_dds(
                cm_south_up[r0:r1_i, c0:c1_i], flags=0x000A1007, mipmaps=True
            )
            lids = patch_active_lids.get((iz, ix), {0, 1, 2})
            d1_tile = detail1_4096[r0:r1_i, c0:c1_i].astype(np.float32)
            d2_tile = detail2_4096[r0:r1_i, c0:c1_i].astype(np.float32)
            if 3 not in lids:
                d1_tile[:, :, 2] += d2_tile[:, :, 0]
                d2_tile[:, :, 0] = 0.0
            if 4 not in lids:
                d1_tile[:, :, 2] += d2_tile[:, :, 1]
                d2_tile[:, :, 1] = 0.0
            if 5 not in lids:
                d1_tile[:, :, 0] += d2_tile[:, :, 2]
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
            detailmaps[f"Detailmaps/tx{ix:02d}x{iz:02d}_1.dds"] = make_dxt1_dds(
                np.clip(np.round(d1_tile * scale[:, :, None]), 0, 255).astype(np.uint8),
                flags=0x00081007, mipmaps=False,
            )
            detailmaps[f"Detailmaps/tx{ix:02d}x{iz:02d}_2.dds"] = make_dxt1_dds(
                np.clip(np.round(d2_tile * scale[:, :, None]), 0, 255).astype(np.uint8),
                flags=0x00081007, mipmaps=False,
            )

    border_coords = [(0, 0), (3, 0), (7, 0), (7, 3), (7, 7), (3, 7), (0, 7), (0, 3)]
    for s_idx, (bix, biz) in enumerate(border_coords):
        colormaps[f"Colormaps/tx_s{s_idx}.dds"] = colormaps[f"Colormaps/tx{bix:02d}x{biz:02d}.dds"]

    # groundhemi.dds
    lx, ly, lz = -0.45, 0.75, -0.48
    llen = math.sqrt(lx * lx + ly * ly + lz * lz)
    ndotl = np.clip((nx * lx + ny * ly + nz * lz) / llen, 0.0, 1.0)
    lm_g = np.clip(np.round(55.0 + 190.0 * ndotl), 0, 255).astype(np.uint8)
    cm_1024_su = np.array(Image.fromarray(cm_south_up).resize((1024, 1024), Image.Resampling.BILINEAR), dtype=np.uint8)
    gh_dds = make_dxt5_dds(np.dstack([cm_1024_su, lm_g[:1024, :1024]]), flags=0x00081007)

    # Update minimap bridges to reflect the widened full-span WWII crossings
    mm_img = Image.open(io.BytesIO(v2_mm_bytes)).convert("RGB")
    mm_dr = ImageDraw.Draw(mm_img)
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        x0 = (b.cx - (b.deck_half + 4.0) * ux + 1024.0) * 0.5
        z0 = 1023.0 - (b.cz - (b.deck_half + 4.0) * uz + 1024.0) * 0.5
        x1 = (b.cx + (b.deck_half + 4.0) * ux + 1024.0) * 0.5
        z1 = 1023.0 - (b.cz + (b.deck_half + 4.0) * uz + 1024.0) * 0.5
        mm_dr.line([(x0, z0), (x1, z1)], fill=(60, 55, 50), width=7)
        mm_dr.line([(x0, z0), (x1, z1)], fill=(238, 220, 168), width=4)
    mm_dds = make_dxt1_dds(np.array(mm_img, dtype=np.uint8), flags=0x00081007, mipmaps=False, header_mips_if_no_chain=1)

    # Lightmaps + Contact Shadows (baked per-build once real WWII buildings are placed)
    return {
        "hp_u16": hp_u16,
        "hp_m": hp_m_q,
        "nx": nx,
        "ny": ny,
        "nz": nz,
        "mat_u8": mat,
        "terraindata_raw": td_bytes,
        "colormaps": colormaps,
        "detailmaps": detailmaps,
        "groundhemi_dds": gh_dds,
        "ingamemap_dds": mm_dds,
        "cm_south_up": cm_south_up,
    }


def clean_visual_vegetation(
    v2_og_raw: np.ndarray,
    v2_ug_raw: np.ndarray,
    hp_m: np.ndarray,
    roads: list[tuple[str, list[tuple[float, float]], bool]],
    bldg_footprints: list[tuple[float, float, float]],
    cp_positions: list[tuple[float, float]],
) -> tuple[np.ndarray, np.ndarray, dict]:
    """Clear visual Overgrowth.raw trees & Undergrowth.raw grass inside buildings, roads, bridges & CPs."""
    og = v2_og_raw.astype(np.uint8).copy()
    ug = v2_ug_raw.astype(np.uint8).copy()
    og_orig_nonzero = int((og > 0).sum())
    ug_orig_active = int((ug != 15).sum())

    clear_im = Image.new("L", (1025, 1025), 0)
    dr = ImageDraw.Draw(clear_im)

    # 1. Clear all WWII building footprints (radius + 1.5 m, min 3.5 m)
    for bx, bz, br in bldg_footprints:
        px = (bx + 1024.0) * 0.5
        pz = (bz + 1024.0) * 0.5
        rp = max(1.8, (br + 1.5) * 0.5)
        dr.ellipse([px - rp, pz - rp, px + rp, pz + rp], fill=255)

    # 2. Clear all compiled roads, cobblestones, macadam, forest trails & railway spur
    for surf, pts, _ in roads:
        _, width, _ = SURFACE_SPECS[surf]
        pts_1k = [((x + 1024.0) * 0.5, (z + 1024.0) * 0.5) for x, z in pts]
        w_px = max(3, int(math.ceil((width + 3.0) * 0.5)))
        dr.line(pts_1k, fill=255, width=w_px)
        r_cap = 0.5 * w_px + 0.5
        for ex, ez in (pts_1k[0], pts_1k[-1]):
            dr.ellipse([ex - r_cap, ez - r_cap, ex + r_cap, ez + r_cap], fill=255)

    # 3. Clear all 3 bridge spans & graded approach causeways
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        vx, vz = math.cos(rad), -math.sin(rad)
        hl = b.deck_half + 16.0
        hw = b.half_w + 3.5
        poly = []
        for s_l, s_w in ((-hl, -hw), (hl, -hw), (hl, hw), (-hl, hw)):
            wx = b.cx + s_l * ux + s_w * vx
            wz = b.cz + s_l * uz + s_w * vz
            poly.append(((wx + 1024.0) * 0.5, (wz + 1024.0) * 0.5))
        dr.polygon(poly, fill=255)

    # 4. Clear 12m flag ring around all 6 Control Points
    for cx, cz in cp_positions:
        px = (cx + 1024.0) * 0.5
        pz = (cz + 1024.0) * 0.5
        dr.ellipse([px - 6.0, pz - 6.0, px + 6.0, pz + 6.0], fill=255)

    clear_mask = np.array(clear_im, dtype=bool)
    wet_mask = hp_m <= (SEA_WATER_LEVEL + 0.35)

    og[clear_mask | wet_mask] = 0
    ug[clear_mask | wet_mask] = 15

    stats = {
        "og_cleared_px": og_orig_nonzero - int((og > 0).sum()),
        "ug_cleared_px": ug_orig_active - int((ug != 15).sum()),
    }
    return og, ug, stats


def rebake_ww2_lightmaps(
    hp_m: np.ndarray,
    nx: np.ndarray,
    ny: np.ndarray,
    nz: np.ndarray,
    bldg_footprints: list[tuple[float, float, float]],
    cm_south_up: np.ndarray,
) -> dict:
    """Re-bake WWII Lightmaps/tx*.dds, SimpleShadowmap*.raw & groundhemi.dds from real WWII buildings & bridges."""
    lx, ly, lz = -0.45, 0.75, -0.48
    llen = math.sqrt(lx * lx + ly * ly + lz * lz)
    ndotl = np.clip((nx * lx + ny * ly + nz * lz) / llen, 0.0, 1.0)

    contact_atten = np.ones((1025, 1025), dtype=np.float32)
    # Contact shadows under all 1,294 real WWII OSM buildings
    for bx, bz, br in bldg_footprints:
        bc = int(np.clip(round((bx + 1024.0) * 0.5), 0, 1024))
        br_r = int(np.clip(round((bz + 1024.0) * 0.5), 0, 1024))
        rad_px = max(2, int(round(br * 0.48)))
        contact_atten[
            max(0, br_r - rad_px) : min(1025, br_r + rad_px + 1),
            max(0, bc - rad_px) : min(1025, bc + rad_px + 1),
        ] = np.minimum(
            contact_atten[
                max(0, br_r - rad_px) : min(1025, br_r + rad_px + 1),
                max(0, bc - rad_px) : min(1025, bc + rad_px + 1),
            ],
            0.78,
        )

    # Contact shadows under all 3 widened WWII bridges (rotated deck footprint)
    yy, xx = np.mgrid[0:1025, 0:1025]
    wx_g = xx.astype(np.float32) * 2.0 - 1024.0
    wz_g = yy.astype(np.float32) * 2.0 - 1024.0
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        vx, vz = math.cos(rad), -math.sin(rad)
        dx = wx_g - b.cx
        dz = wz_g - b.cz
        along = np.abs(dx * ux + dz * uz)
        across = np.abs(dx * vx + dz * vz)
        mask = (along <= b.deck_half) & (across <= b.half_w + 2.0)
        contact_atten[mask] = np.minimum(contact_atten[mask], 0.76)

    lm_g_1025 = np.clip(np.round((55.0 + 190.0 * ndotl) * contact_atten), 0, 255).astype(np.uint8)
    lm_b_1025 = np.clip(np.round((185.0 + 45.0 * ny) * contact_atten), 0, 255).astype(np.uint8)
    lm_r_1025 = np.clip(np.round((np.clip(SEA_WATER_LEVEL - hp_m, 0.0, 3.0) / 3.0) * 255.0), 0, 255).astype(np.uint8)
    lm_1025 = np.stack([lm_r_1025, lm_g_1025, lm_b_1025], axis=-1)
    lm_4096 = np.array(Image.fromarray(lm_1025).resize((4096, 4096), Image.Resampling.BILINEAR))

    lightmaps: dict[str, bytes] = {}
    for iz in range(8):
        for ix in range(8):
            r0, r1_i = iz * 512, (iz + 1) * 512
            c0, c1_i = ix * 512, (ix + 1) * 512
            lightmaps[f"Lightmaps/tx{ix:02d}x{iz:02d}.dds"] = make_dxt1_dds(
                lm_4096[r0:r1_i, c0:c1_i], flags=0x00021007, mipmaps=True
            )

    ss_u8 = lm_g_1025[:1024, :1024].copy()
    cm_1024_su = np.array(Image.fromarray(cm_south_up).resize((1024, 1024), Image.Resampling.BILINEAR), dtype=np.uint8)
    gh_dds = make_dxt5_dds(np.dstack([cm_1024_su, ss_u8]), flags=0x00081007)

    return {
        "lightmaps": lightmaps,
        "simple_shadowmap": ss_u8.tobytes(),
        "simple_shadowmapio": ss_u8.tobytes() + (b"\xff" * 28),
        "groundhemi_dds": gh_dds,
    }
