#!/usr/bin/env python3
"""
Build and deploy both historical May 1945 Ljubljana levels for Forgotten Hope 2
(Refractor 2 WWII mod):

  1. `slovenia_golovec_ww2`     — Pre-Dawn Asymmetric Breakthrough (May 9, 1945, 03:30 AM)
       Axis holds 5 of 6 Control Points along the fortified Zica bunker & barbed-wire ring;
       Yugoslav Partisans (7th Slovenian Corps / 29th Herzegovinian Div.) start on Golovec
       Ridge with higher tickets & faster spawns to breach the line.
  2. `slovenia_golovec_ww2_day` — Daylight Head-On Conquest (May 8, 1945)
       Crisp May daylight with balanced Head-On Conquest ownership (1 HQ each, 4 neutral)
       across the exact same Zica fortifications, landmarks, and May 1945 force mix.

Both reuse the verified 1:1 2km x 2km GURS LiDAR terrain, 6-layer PR-style detailmaps,
colormap, roads, custom Partisan/Axis flags (per-level archives), and compiled unified
1-island binary bot navmesh from `slovenia_golovec_v2`.
"""

import io
import math
import os
import re
import shutil
import struct
import sys
import zipfile
from xml.sax.saxutils import escape as xml_escape

import numpy as np
from PIL import Image, ImageDraw, ImageFont

WORKSPACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V2_DIR = os.path.join(WORKSPACE, "levels", "slovenia_golovec_v2")
V2_SRV = os.path.join(V2_DIR, "server.zip")
V2_CLI = os.path.join(V2_DIR, "client.zip")

FH2_ROOT = "/media/ator/Tera/Bf2/FH2_Standalone"
FH2_MOD = os.path.join(FH2_ROOT, "mods", "fh2")
BF2_MOD = "/media/ator/Tera/Bf2/Battlefield 2/mods/bf2"

SEA_WATER_LEVEL = 269.50

sys.path.insert(0, os.path.join(WORKSPACE, "scripts"))
from compile_slovenia_golovec_v2 import make_dxt5_dds


def make_bgra8888_dds(img_rgba: Image.Image) -> bytes:
    """Write uncompressed 32-bit BGRA8888 DDS matching BF2/FH2 HUD flag icon format."""
    arr = np.array(img_rgba.convert("RGBA"), dtype=np.uint8)
    h, w, _ = arr.shape
    bgra = arr[:, :, [2, 1, 0, 3]].tobytes()
    header = struct.pack(
        "<4sIIIIIII44sIIIIIIII",
        b"DDS ",
        124,
        0x0002100F,
        h,
        w,
        w * 4,
        0,
        1,
        b"\x00" * 44,
        32,
        0x00000041,
        0,
        32,
        0x00FF0000,
        0x0000FF00,
        0x000000FF,
        0xFF000000,
    )
    caps = struct.pack("<IIIII", 0x00001000, 0, 0, 0, 0)
    return header + caps + bgra


def draw_star(draw: ImageDraw.ImageDraw, cx: float, cy: float, r_outer: float, r_inner: float, fill, outline=None):
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * (math.pi / 5)
        r = r_outer if i % 2 == 0 else r_inner
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    draw.polygon(pts, fill=fill, outline=outline)


def make_partisan_flag_image(w: int, h: int, cloth_shade: bool = False) -> Image.Image:
    """Yugoslav Partisans (NOVJ): Blue / White / Red horizontal tricolor + centered red star."""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    dr = ImageDraw.Draw(img)
    b1 = h // 3
    b2 = (2 * h) // 3
    dr.rectangle([0, 0, w, b1], fill=(22, 62, 152, 255))
    dr.rectangle([0, b1, w, b2], fill=(238, 236, 228, 255))
    dr.rectangle([0, b2, w, h], fill=(190, 28, 32, 255))
    if cloth_shade:
        dr.rectangle([0, 0, max(12, w // 28), h], fill=(168, 158, 138, 255))
    r_out = min(w, h) * 0.24
    r_in = r_out * 0.39
    cx = w * (0.52 if cloth_shade else 0.5)
    draw_star(dr, cx, h * 0.5, r_out * 1.07, r_in * 1.07, fill=(215, 178, 56, 255))
    draw_star(dr, cx, h * 0.5, r_out, r_in, fill=(202, 22, 26, 255))
    if cloth_shade:
        arr = np.array(img, dtype=np.float32)
        xs = np.linspace(0, 6 * math.pi, w)[None, :, None]
        wave = 0.90 + 0.08 * np.sin(xs)
        arr[:, :, :3] = np.clip(arr[:, :, :3] * wave, 0, 255)
        img = Image.fromarray(arr.astype(np.uint8), "RGBA")
    return img


def make_axis_balkenkreuz_image(w: int, h: int, cloth_shade: bool = False) -> Image.Image:
    """Clean historical Axis Wehrmacht Balkenkreuz / Iron Cross banner (no swastika)."""
    img = Image.new("RGBA", (w, h), (58, 62, 58, 255))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, w, h], fill=(74, 78, 72, 255))
    bw = max(4, h // 10)
    dr.rectangle([0, 0, w, bw], fill=(138, 28, 28, 255))
    dr.rectangle([0, h - bw, w, h], fill=(138, 28, 28, 255))
    if cloth_shade:
        dr.rectangle([0, 0, max(12, w // 28), h], fill=(158, 152, 138, 255))
    cx = w * (0.52 if cloth_shade else 0.5)
    cy = h * 0.5
    arm_len = min(w, h) * 0.34
    arm_w = arm_len * 0.28
    border = max(3, arm_w * 0.28)
    dr.rectangle([cx - arm_len, cy - arm_w - border, cx + arm_len, cy + arm_w + border], fill=(238, 236, 228, 255))
    dr.rectangle([cx - arm_w - border, cy - arm_len, cx + arm_w + border, cy + arm_len], fill=(238, 236, 228, 255))
    dr.rectangle([cx - arm_len + border, cy - arm_w * 0.65, cx + arm_len - border, cy + arm_w * 0.65], fill=(22, 22, 22, 255))
    dr.rectangle([cx - arm_w * 0.65, cy - arm_len + border, cx + arm_w * 0.65, cy + arm_len - border], fill=(22, 22, 22, 255))
    if cloth_shade:
        arr = np.array(img, dtype=np.float32)
        xs = np.linspace(0, 6 * math.pi, w)[None, :, None]
        wave = 0.90 + 0.08 * np.sin(xs)
        arr[:, :, :3] = np.clip(arr[:, :, :3] * wave, 0, 255)
        img = Image.fromarray(arr.astype(np.uint8), "RGBA")
    return img


def build_custom_flag_archives(out_dir: str):
    """Build per-level custom_client.zip & custom_menu_client.zip with Partisan & Axis flags."""
    with zipfile.ZipFile(os.path.join(FH2_MOD, "objects_statics_client_common.zip"), "r") as z:
        flag4_base = np.array(Image.open(io.BytesIO(z.read("StaticObjects/common/textures/flag4_c.dds"))).convert("RGBA"))
        flag2_base = np.array(Image.open(io.BytesIO(z.read("StaticObjects/common/textures/flag2_c.dds"))).convert("RGBA"))

    flag4_mod = flag4_base.copy()
    flag4_mod[0:288, :, :] = np.array(make_partisan_flag_image(512, 288, cloth_shade=True))
    flag2_mod = flag2_base.copy()
    flag2_mod[0:288, :, :] = np.array(make_axis_balkenkreuz_image(512, 288, cloth_shade=True))

    custom_cli_path = os.path.join(out_dir, "custom_client.zip")
    with zipfile.ZipFile(custom_cli_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("staticobjects/common/textures/flag4_c.dds", make_dxt5_dds(flag4_mod))
        z.writestr("staticobjects/common/textures/flag2_c.dds", make_dxt5_dds(flag2_mod))

    yu_96 = make_bgra8888_dds(make_partisan_flag_image(96, 96, cloth_shade=False))
    ax_96 = make_bgra8888_dds(make_axis_balkenkreuz_image(96, 96, cloth_shade=False))
    yu_64 = make_bgra8888_dds(make_partisan_flag_image(64, 64, cloth_shade=False))
    ax_64 = make_bgra8888_dds(make_axis_balkenkreuz_image(64, 64, cloth_shade=False))

    custom_menu_path = os.path.join(out_dir, "custom_menu_client.zip")
    with zipfile.ZipFile(custom_menu_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("HUD/Texture/Ingame/Flags/Icons/Hud/Score/RU/scoreBoard_Flag.dds", yu_96)
        z.writestr("HUD/Texture/Ingame/Flags/Icons/Hud/Score/DE/scoreBoard_Flag.dds", ax_96)
        for name in ("miniMap_CP.dds", "miniMap_CPBase.dds", "miniMap_Flag.dds"):
            z.writestr(f"HUD/Texture/Ingame/Flags/Icons/Minimap/RU/{name}", yu_64)
            z.writestr(f"HUD/Texture/Ingame/Flags/Icons/Minimap/DE/{name}", ax_64)

    return custom_cli_path, custom_menu_path


def find_mounted_template_names() -> tuple[set[str], set[str]]:
    """Scan all FH2 + BF2 server archives to collect verified `.con` template names and `.inc` paths."""
    server_zips = [
        os.path.join(FH2_MOD, "objects_server.zip"),
        os.path.join(FH2_MOD, "objects_vehicles_server.zip"),
        os.path.join(FH2_MOD, "objects_weapons_server.zip"),
        os.path.join(FH2_MOD, "objects_statics_server.zip"),
        os.path.join(BF2_MOD, "Objects_server.zip"),
    ]
    templates = set()
    incs = set()
    for zp in server_zips:
        if not os.path.exists(zp):
            continue
        with zipfile.ZipFile(zp, "r") as z:
            for n in z.namelist():
                nl = n.lower().replace("\\", "/")
                if nl.endswith(".inc"):
                    incs.add(nl)
                if nl.endswith(".con"):
                    templates.add(os.path.basename(nl)[:-4])
                    if any(nl.startswith(p) for p in ("vehicles/", "weapons/", "soldiers/", "kits/")):
                        try:
                            txt = z.read(n).decode("latin1", errors="ignore")
                            for m in re.finditer(
                                r"ObjectTemplate\.create\s+(?:PlayerControlObject|DestroyableObject|Kit|Soldier)\s+(\S+)",
                                txt, re.I,
                            ):
                                templates.add(m.group(1).lower())
                        except Exception:
                            pass
    with zipfile.ZipFile(os.path.join(FH2_MOD, "objects_server.zip"), "r") as z:
        for n in z.namelist():
            if n.lower().startswith("kits/") and n.lower().endswith(".inc"):
                txt = z.read(n).decode("latin1", errors="ignore")
                for m in re.finditer(r"ObjectTemplate\.create\s+Kit\s+(\S+)", txt, re.I):
                    templates.add(m.group(1).lower())
    return templates, incs


def build_predawn_sky_con(level_id: str) -> bytes:
    """May 9, 1945 ~03:30 AM pre-dawn twilight with low Ljubljanica river mist fog."""
    return (
        "Lightmanager.init\r\n"
        "Lightmanager.skycolor 0.14/0.19/0.29\r\n"
        "Lightmanager.ambientcolor 0.24/0.29/0.38\r\n"
        "Lightmanager.sunColor 0.42/0.46/0.58\r\n"
        "Lightmanager.sunSpecColor 0.45/0.50/0.62\r\n"
        "if v_arg1 == BF2Editor\r\n"
        "LightSettings.TerrainSunColor 0.36/0.42/0.56\r\n"
        "LightSettings.TerrainSkyColor 0.18/0.24/0.36\r\n"
        "LightmapSettings.waterSunIntensity 0.35\r\n"
        "else\r\n"
        "terrain.sunColor 0.36/0.42/0.56\r\n"
        "terrain.GIColor 0.18/0.24/0.36\r\n"
        "terrain.waterSunIntensity 0.35\r\n"
        "endIf\r\n"
        "Lightmanager.staticSunColor 0.36/0.42/0.54\r\n"
        "Lightmanager.staticSpecularColor 0.40/0.46/0.58\r\n"
        "Lightmanager.staticSkyColor 0.16/0.22/0.34\r\n"
        "Lightmanager.singlePointColor 0.22/0.24/0.28\r\n"
        "Lightmanager.sunDirection -0.680000/-0.220000/-0.700000\r\n"
        "Lightmanager.enableSun 1\r\n"
        "Lightmanager.effectSunColor 0.50/0.55/0.68\r\n"
        "Lightmanager.effectShadowColor 0.30/0.35/0.46\r\n"
        "Lightmanager.defaultEffectLightAffectionFactor 1\r\n"
        "Lightmanager.hemilerpbias 0.25\r\n"
        f"hemiMapManager.setBaseHemiMap Levels/{level_id}/groundhemi 0.000000/0.000000/0.000000 2048.000000 500.000000\r\n"
        "Lightmanager.treeAmbientColor 0.18/0.23/0.30\r\n"
        "Lightmanager.treeSunColor 0.34/0.40/0.50\r\n"
        "Lightmanager.treeSkyColor 0.22/0.28/0.40\r\n"
        "\r\n"
        "if v_arg1 == BF2Editor\r\n"
        "else\r\n"
        "run /Common/Sky/SkyDome/skydome.con\r\n"
        "run /Common/Sky/Flare/flaresprite.con\r\n"
        "endIf\r\n"
        "\r\n"
        "Skydome.skyTemplate skydome\r\n"
        "Skydome.cloudTemplate cloudlayer\r\n"
        "Skydome.hasCloudLayer 1\r\n"
        "Skydome.hasCloudLayer2 0\r\n"
        "Skydome.scrolldirection 0.03/0.01\r\n"
        "Skydome.scrolldirection2 0.05/0.03\r\n"
        "Skydome.cloudTexture common\\textures\\cloud\\cloud11\r\n"
        "Skydome.cloudTexture2 common\\textures\\cloud\\Cloud03\r\n"
        "Skydome.skyTexture common\\textures\\sky\\dragonvalley\r\n"
        "Skydome.domeRotation 170\r\n"
        "Skydome.fadeCloudsDistances 320/460\r\n"
        "Skydome.cloudLerpFactors 0.65/0.7\r\n"
        "Skydome.flareTexture common\\textures\\sunflare\\Sunglow_32bit_Star\r\n"
        "Skydome.flareDirection -0.68/0.22/-0.70\r\n"
        "\r\n"
        "Renderer.fogColor 62.00/74.00/92.00\r\n"
        "Renderer.fogStartEndAndBase 30.00/420.00/1.00/0.72\r\n"
    ).encode("latin1")


def build_ww2_static_objects(v2_so: str, sample_h, templates: set[str]) -> str:
    """
    Upgrade base V2 StaticObjects.con with:
      1. Grounded FH2 sandbags (`sandbg_6m` re-seated to terrain height, fixing +0.48m float)
         and anti-tank hedgehogs (`hedgehog`).
      2. Authentic Grad Fuzine Renaissance castle complex (`chateaux`, `crete_castle_tower1`,
         `crete_castle_tower2`, `crete_castle_10m_gate`, `crete_castle_10m` curtain walls),
         replacing modern village houses, flat powerstation box, and oversized steel dam trusses.
      3. Low stone river weir crest & grounded riverbed `rock2m` boulder.
      4. SE Ljubljana 'Zica' fortifications (bunkers, barbed wire, mine signs, AT cover).
    """
    static_remap = {
        "mi_sandbags_circle_half": "sandbg_6m",
        "concretebarrier": "hedgehog",
    }
    for old_t, new_t in static_remap.items():
        assert new_t.lower() in templates, f"Missing FH2 static remap target: {new_t}"

    # Remove oversized dam trusses & modern placeholder buildings on the Grad Fuzine castle footprint
    remove_targets = [
        ("dam_ironbridge_part2", -264.0, 542.0),
        ("dam_ironbridge_part2", -230.0, 554.0),
        ("chpowerstation",       -284.0, 564.0),
        ("ch_house_modern_02",   -272.2, 568.3),
        ("ch_house_modern_02",   -293.4, 607.1),
        ("ch_house_modern_02_v2", -312.4, 557.9),
        ("brickwall",            -272.0, 567.0),
        ("brickwall",            -295.0, 610.0),
    ]

    # Parse and rewrite object blocks cleanly so remapped sandbags & rocks get exact grounded Y
    block_re = re.compile(
        r"Object\.create\s+(\S+)\s*\r?\n"
        r"Object\.absolutePosition\s+([-\d.]+)/([-\d.]+)/([-\d.]+)\s*\r?\n"
        r"Object\.rotation\s+([-\d.]+)/([-\d.]+)/([-\d.]+)\s*\r?\n"
        r"(?:Object\.layer\s+\S+\s*\r?\n?)?",
    )

    removed_count = 0
    regrounded_sandbags = 0
    regrounded_rocks = 0

    def _rewrite_block(m: re.Match) -> str:
        nonlocal removed_count, regrounded_sandbags, regrounded_rocks
        tpl, xs, ys, zs, r0, r1, r2 = m.groups()
        ox, oy, oz = float(xs), float(ys), float(zs)
        tl = tpl.lower()

        for rt, rx, rz in remove_targets:
            if tl == rt and math.hypot(ox - rx, oz - rz) < 6.0:
                removed_count += 1
                return ""

        new_tpl = static_remap.get(tl, tpl)
        new_y = oy
        if tl == "mi_sandbags_circle_half":
            # FH2 sandbg_6m pivot is at -0.02m (not -0.50m like vanilla mi_sandbags_circle_half)
            new_y = sample_h(ox, oz)
            regrounded_sandbags += 1
        elif tl == "rock2m":
            ty = sample_h(ox, oz)
            if oy - 0.85 > ty + 0.25:
                new_y = ty + 0.65
                regrounded_rocks += 1

        return (
            f"Object.create {new_tpl}\r\n"
            f"Object.absolutePosition {ox:.3f}/{new_y:.3f}/{oz:.3f}\r\n"
            f"Object.rotation {r0}/{r1}/{r2}\r\n"
            f"Object.layer 1\r\n"
        )

    ww2_so = block_re.sub(_rewrite_block, v2_so)
    print(f"   Castle cleanup: removed={removed_count}, regrounded sandbags={regrounded_sandbags}, rocks={regrounded_rocks}")

    placements = []

    # 0. Authentic Grad Fuzine Renaissance Castle complex on NW bank facing Fuzine_Castle_Bridge
    castle_templates = ("chateaux", "crete_castle_tower1", "crete_castle_tower2", "crete_castle_10m_gate", "crete_castle_10m")
    for ct in castle_templates:
        assert ct in templates, f"Missing FH2 castle template: {ct}"

    def add_placed(tpl: str, px: float, py: float, pz: float, pyaw: float):
        placements.append((tpl, px, py, pz, pyaw))

    # Main castle palace facing ESE toward the bridge (sin(116), cos(116) = (+0.899, -0.438))
    add_placed("chateaux",              -290.0, sample_h(-290.0, 594.0) + 1.40, 594.0, 116.0)
    # Gatehouse wall perpendicular to bridge (X normal points (+0.899, -0.438) at yaw=26 deg)
    add_placed("crete_castle_10m_gate", -262.0, sample_h(-262.0, 588.0) - 0.35, 588.0,  26.0)
    # Flanking curtain walls & corner towers parallel to river edge (yaw=26 deg, Z-axis = (0.438, 0.899))
    add_placed("crete_castle_10m",      -266.4, sample_h(-266.4, 579.0) - 0.35, 579.0,  26.0)
    add_placed("crete_castle_10m",      -257.6, sample_h(-257.6, 597.0) - 0.35, 597.0,  26.0)
    add_placed("crete_castle_tower1",   -269.0, sample_h(-269.0, 573.0) + 0.35, 573.0,  26.0)
    add_placed("crete_castle_tower2",   -255.0, sample_h(-255.0, 603.0) + 0.35, 603.0,  26.0)
    # Low stone weir crest across the river channel (top ~1.3m above 269.50m water surface, unobstructed view!)
    add_placed("crete_castle_10m",      -258.0, 263.80, 544.0, 69.6)
    add_placed("crete_castle_10m",      -248.5, 263.80, 547.5, 69.6)
    add_placed("crete_castle_10m",      -239.0, 263.80, 551.0, 69.6)

    # 1. Concrete bunkers along the historical Zica / Sv. Urh / Bridgehead / Grad Fuzine line
    for tpl, px, pz, pyaw in [
        ("fh_eu_bunker1",  320.0, -560.0, 175.0),
        ("bunkerbox",      398.0, -548.0, 165.0),
        ("bunkerbox",      316.0, -162.0, 160.0),
        ("bunkerbox",       78.0,  426.0, 195.0),
        ("fh_eu_bunker1", -158.0,  526.0, 185.0),
        ("bunkerbox",     -218.0,  522.0, 140.0),
    ]:
        py = sample_h(px, pz)
        if py >= SEA_WATER_LEVEL + 0.35:
            add_placed(tpl, px, py, pz, pyaw)

    # 2. Segmented Zica barbed-wire perimeter arc with intentional assault gaps
    wire_arcs = [
        [(-340.0, 440.0), (-290.0, 465.0), (-245.0, 488.0), (-145.0, 495.0), (-85.0, 470.0)],
        [(180.0, -595.0), (225.0, -590.0), (275.0, -582.0), (315.0, -578.0)],
        [(392.0, -570.0), (445.0, -558.0), (495.0, -542.0), (545.0, -520.0)],
        [(260.0, -180.0), (295.0, -172.0)],
        [(395.0, -155.0), (435.0, -148.0)],
    ]
    wire_idx = 0
    for arc in wire_arcs:
        for i in range(len(arc) - 1):
            x0, z0 = arc[i]
            x1, z1 = arc[i + 1]
            dx, dz = x1 - x0, z1 - z0
            dist = math.hypot(dx, dz)
            yaw = math.degrees(math.atan2(dx, dz))
            steps = max(2, int(round(dist / 14.0)))
            for s in range(steps):
                if wire_idx % 6 == 4:
                    wire_idx += 1
                    continue
                t = (s + 0.5) / steps
                wx, wz = x0 + dx * t, z0 + dz * t
                wy = sample_h(wx, wz)
                if wy >= SEA_WATER_LEVEL + 0.35:
                    tpl = "barbedfence2" if (wire_idx % 2 == 0) else "barbedfence3"
                    add_placed(tpl, wx, wy, wz, yaw)
                    if wire_idx % 5 == 0:
                        my = sample_h(wx + 1.5, wz - 4.0)
                        if my >= SEA_WATER_LEVEL + 0.35:
                            add_placed("common_minesignal_german", wx + 1.5, my, wz - 4.0, yaw)
                wire_idx += 1

    # 3. Anti-tank hedgehogs, dragon's teeth & sandbags flanking bridge approaches
    for tpl, px, pz, pyaw in [
        ("hedgehog",       -242.0,  562.0, 116.0),
        ("hedgehog",       -222.0,  560.0, 116.0),
        ("hedgehog",       -106.0,  568.0,   6.8),
        ("hedgehog",        -88.0,  568.0,   6.8),
        ("dragonteeth_1a",  346.0, -104.0,  12.0),
        ("dragonteeth_1a",  370.0, -100.0,  12.0),
        ("dragonteeth_1a",  376.0,  -98.0,  12.0),
        ("sandbg_6m",       330.0, -562.0, 175.0),
        ("sandbg_6m",       386.0, -552.0, 168.0),
        ("sandbg_6m",       106.0,  432.0,  45.0),
        ("sandbg_6m",       118.0,  438.0, -45.0),
        ("sandbg_6m",      -172.0,  532.0, 185.0),
        ("sandbg_6m",      -204.0,  532.0, 165.0),
    ]:
        py = sample_h(px, pz)
        if py >= SEA_WATER_LEVEL + 0.35:
            add_placed(tpl, px, py, pz, pyaw)

    lines = ["\r\nrem *** Grad Fuzine Renaissance Castle & May 1945 Zica Fortifications ***"]
    added = 0
    for tpl, px, py, pz, pyaw in placements:
        assert tpl.lower() in templates, f"Missing FH2 static fortification template: {tpl}"
        if abs(px) > 945.0 or abs(pz) > 945.0:
            continue
        lines.append(f"Object.create {tpl}")
        lines.append(f"Object.absolutePosition {px:.3f}/{py:.3f}/{pz:.3f}")
        lines.append(f"Object.rotation {pyaw:.1f}/0.0/0.0")
        lines.append("Object.layer 1")
        added += 1

    print(f"   Added {added} castle, stone weir, and May 1945 Zica fortification objects")
    return ww2_so.rstrip() + "\r\n" + "\r\n".join(lines) + "\r\n"


def generate_ww2_loadmap(src_png: str, out_dir: str, cps: list, title: str, subtitle: str, legend: str, is_predawn: bool):
    """Create archival WWII tactical loadmap and menumaps."""
    base = Image.open(src_png).convert("RGB").resize((800, 600), Image.Resampling.LANCZOS)
    arr = np.array(base, dtype=np.float32)
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    if is_predawn:
        # Cool May 9, 1945 pre-dawn twilight tint
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 0.42 + lum * 0.16, 0, 255)
        arr[:, :, 1] = np.clip(arr[:, :, 1] * 0.48 + lum * 0.20, 0, 255)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * 0.62 + lum * 0.30, 0, 255)
        bar_bg = (14, 20, 32, 220)
        accent = (72, 118, 178, 255)
    else:
        # Warm archival daylight military topo tint
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 0.72 + lum * 0.34, 0, 255)
        arr[:, :, 1] = np.clip(arr[:, :, 1] * 0.72 + lum * 0.28, 0, 255)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * 0.58 + lum * 0.22, 0, 255)
        bar_bg = (22, 24, 18, 210)
        accent = (168, 42, 34, 255)

    img = Image.fromarray(arr.astype(np.uint8), "RGB")
    dr = ImageDraw.Draw(img, "RGBA")
    try:
        font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 21)
        font_xs = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 11)
    except Exception:
        font_lg = font_xs = ImageFont.load_default()

    dr.rectangle([0, 0, 800, 62], fill=bar_bg)
    dr.rectangle([0, 62, 800, 65], fill=accent)
    dr.text((18, 10), title, fill=(242, 236, 214, 255), font=font_lg)
    dr.text((18, 38), subtitle, fill=(210, 205, 182, 255), font=font_xs)
    dr.rectangle([0, 560, 800, 600], fill=bar_bg)
    dr.text((18, 572), legend, fill=(228, 222, 198, 255), font=font_xs)

    os.makedirs(out_dir, exist_ok=True)
    img.save(os.path.join(out_dir, "loadmap.png"))

    mm = Image.open(src_png).convert("RGB").resize((512, 512), Image.Resampling.LANCZOS)
    if is_predawn:
        marr = np.array(mm, dtype=np.float32)
        marr[:, :, 0] *= 0.62
        marr[:, :, 1] *= 0.70
        marr[:, :, 2] = np.clip(marr[:, :, 2] * 0.88 + 18.0, 0, 255)
        mm = Image.fromarray(marr.astype(np.uint8), "RGB")
    md = ImageDraw.Draw(mm, "RGBA")
    for cp_id, cp_key, label, wx, wz, team in cps:
        px = int((wx + 1024.0) / 2048.0 * 512.0)
        py = int((1024.0 - wz) / 2048.0 * 512.0)
        col = (205, 38, 38, 235) if team == 1 else (62, 66, 62, 235) if team == 2 else (235, 218, 165, 225)
        md.ellipse([px - 9, py - 9, px + 9, py + 9], fill=col, outline=(255, 255, 255, 255), width=2)
        short = label.split("(")[0].strip()
        md.text((px + 12, py - 7), short, fill=(255, 250, 235, 255), font=font_xs)

    for mode in ("gpm_cq", "gpm_coop", "sp1"):
        for sz in ("16", "32", "64"):
            mm.save(os.path.join(out_dir, f"{mode}_{sz}_menumap.png"))


def write_utxt_localization(level_id: str, display_name: str, briefing: str, cps: list):
    """Write dedicated UTF-16LE BOM localization file into FH2 localization/english/."""
    loc_dir = os.path.join(FH2_MOD, "localization", "english")
    os.makedirs(loc_dir, exist_ok=True)
    utxt_path = os.path.join(loc_dir, f"{level_id}.utxt")
    entries = [
        (f"HUD_LEVELNAME_{level_id}", display_name),
        (f"LOADINGSCREEN_MAPDESCRIPTION_{level_id}", briefing),
    ]
    for _, cp_key, label, _, _, _ in cps:
        entries.append((cp_key, label))
    content = "\r\n".join(f"{k}\x1b\x1b{v}\x1b\x1b" for k, v in entries) + "\r\n"
    with open(utxt_path, "wb") as f:
        f.write(b"\xff\xfe" + content.encode("utf-16-le"))
    print(f"   Wrote UTF-16LE localization: {utxt_path} ({len(entries)} entries)")


def build_variant(variant: dict, templates: set[str], incs: set[str], v2_data: dict):
    level_id = variant["level_id"]
    is_predawn = variant["is_predawn"]
    is_breakthrough = variant["is_breakthrough"]

    out_dir = os.path.join(WORKSPACE, "levels", level_id)
    info_dir = os.path.join(out_dir, "info")
    deploy_dir = os.path.join(FH2_MOD, "levels", level_id)
    os.makedirs(info_dir, exist_ok=True)

    print(f"\n=== Building {level_id} ({variant['display_name']}) ===")
    hp = v2_data["hp"]

    def sample_h(wx: float, wz: float) -> float:
        c = int(round((wx + 1024.0) / 2.0))
        r = int(round((wz + 1024.0) / 2.0))
        return float(hp[max(0, min(1024, r)), max(0, min(1024, c))])

    team1_kits = [
        (0, "RE_Scout", "re_light_soldier_telogrieka", "kits/re/re_scout.inc"),
        (1, "RE_SMGAssault", "re_heavy_soldier_telogrieka", "kits/re/re_smgassault.inc"),
        (2, "RE_RifleAssault", "re_light_soldier_telogrieka", "kits/re/re_rifleassault.inc"),
        (3, "RE_LMG_Limited", "re_heavy_soldier_telogrieka_alt", "kits/re/re_lmg_limited.inc"),
        (4, "RE_Engineer_satchel", "re_light_soldier_telogrieka", "kits/re/re_engineer_satchel.inc"),
        (5, "RE_AntitankAssault_faustnik_Limited", "re_heavy_soldier_telogrieka", "kits/re/re_antitankassault_faustnik_limited.inc"),
        (6, "RE_NCO", "re_nco_soldier_telogrieka", "kits/re/re_nco.inc"),
    ]
    team2_kits = [
        (0, "GW_Scout", "Gcwhcamo_sumpf", "kits/gw/gw_scout.inc"),
        (1, "GW_SMGAssault_Limited", "Gcwhcamo_splitter", "kits/gw/gw_smgassault_limited.inc"),
        (2, "GW_RifleAssault", "Gcwhcamo_sumpf", "kits/gw/gw_rifleassault.inc"),
        (3, "GW_LMG_MG42_Limited", "Gcwhcamo_sumpf", "kits/gw/gw_lmg_mg42_limited.inc"),
        (4, "GW_Engineer", "Gcwhcamo_splitter", "kits/gw/gw_engineer.inc"),
        (5, "GW_AntitankAssault60m_Limited", "Gcwhcamo_sumpf_splitter", "kits/gw/gw_antitankassault60m_limited.inc"),
        (6, "GW_NCO", "Gcwhcamo_nco", "kits/gw/gw_nco.inc"),
    ]
    for _, kit, soldier, inc in team1_kits + team2_kits:
        assert kit.lower() in templates, f"Missing kit: {kit}"
        assert soldier.lower() in templates, f"Missing soldier: {soldier}"
        assert inc.lower() in incs, f"Missing .inc: {inc}"

    pickup_kits = [
        # Partisan Allied-aid / Soviet pickup crates (Team 1)
        ("BW_PickUpSupportBrenMK2", "kits/spawnable/bw_pickupsupportbrenmk2.inc"),
        ("BW_PickUpAssaultStenMK2", "kits/spawnable/bw_pickupassaultstenmk2.inc"),
        ("BW_PickUpAntitankPiat",   "kits/spawnable/bw_pickupantitankpiat.inc"),
        ("RE_PickUpAssaultPPSh41",  "kits/spawnable/re_pickupassaultppsh41.inc"),
        ("RE_PickUpSniper",         "kits/spawnable/re_pickupsniper.inc"),
        # Axis Rearguard pickup crates (Team 2)
        ("GW_PickUpAssaultStG44",   "kits/spawnable/gw_pickupassaultstg44.inc"),
        ("GW_PickUpAssaultG43",     "kits/spawnable/gw_pickupassaultg43.inc"),
        ("GE_PickUpMG42Lafette",    "kits/spawnable/ge_pickupmg42lafette.inc"),
        ("GW_PickUpPanzerfaust60m", "kits/spawnable/gw_pickuppanzerfaust60m.inc"),
        ("GW_PickUpSniperK98Late",  "kits/spawnable/gw_pickupsniperk98late.inc"),
    ]
    for p_tpl, p_inc in pickup_kits:
        assert p_tpl.lower() in templates, f"Missing pickup kit: {p_tpl}"
        assert p_inc.lower() in incs, f"Missing pickup .inc: {p_inc}"

    # Starting CP ownership: Breakthrough = Axis holds 5/6; Daylight Conquest = 1 each + 4 neutral
    cps = [
        (1, f"CP_64_{level_id}_partisan_hq",   "Golovec Ridge (Stab NOVJ)",                     -150.0, -680.0, 1),
        (2, f"CP_64_{level_id}_zadvor",        "Zadvor Zica Bunker Line (Bunkerji Zadvor)",      360.0, -520.0, 2 if is_breakthrough else 0),
        (3, f"CP_64_{level_id}_zadvor_bridge", "Zadvor Bridge (Most Zadvor)",                    340.0, -140.0, 2 if is_breakthrough else 0),
        (4, f"CP_64_{level_id}_vevce_mill",    "Papirnica Vevce (Paper Mill Strongpoint)",       110.0,  440.0, 2 if is_breakthrough else 0),
        (5, f"CP_64_{level_id}_grad_fuzine",   "Grad Fuzine (Axis Command & Mortar Battery)",   -190.0,  545.0, 2 if is_breakthrough else 0),
        (6, f"CP_64_{level_id}_axis_hq",       "Fuzine North Bank (Axis Retreat Corridor)",     -120.0,  810.0, 2),
    ]
    for cp_id, cp_key, label, wx, wz, team in cps:
        th = sample_h(wx, wz)
        assert th >= SEA_WATER_LEVEL + 0.5, f"CP {cp_key} underwater: {th:.2f}m"

    custom_cli, custom_menu = build_custom_flag_archives(out_dir)
    ww2_so = build_ww2_static_objects(v2_data["so"], sample_h, templates)

    # ClientArchives.con & tmp.con
    client_archives_con = (
        f"fileManager.mountArchive levels/{level_id}/custom_client.zip Objects\r\n"
        f"fileManager.mountArchive levels/{level_id}/custom_menu_client.zip Menu\r\n"
    ).encode("latin1")

    tmp_lines = ["rem $fh2_donotread", "rem *** KIT LOADERS ***"]
    all_incs = sorted(set([x[3] for x in team1_kits + team2_kits] + [x[1] for x in pickup_kits]))
    for inc in all_incs:
        tmp_lines.append(f"run ../../objects/{inc}")
    tmp_lines += [
        "",
        "rem *** KITSETS ***",
        "run ../../objects/kits/re/cold/re_kits.inc",
        "run ../../objects/kits/gc/gcwhcamo_kits.inc",
        "",
        "rem *** KIT SPAWNERS ***",
        "run ../../objects/kits/re/re_kits_spawner.inc",
        "run ../../objects/kits/gc/gcwhcamo_kits_spawner.inc",
        "rem $fh2_read",
        "",
        "run clientarchives.con",
        "run ../../objects/Common/CommonSpawners.con",
        "",
        "terrainCuller.lodSwitchDistance 300",
        "terrainCuller.baseCellSize 128",
        "renderer.roadLodDistMod 0.5",
        "renderer.roadDepthBias -0.000001",
        "renderer.roadSlopeScaleDepthBias -3",
        "",
    ]
    tmp_con = ("\r\n".join(tmp_lines)).encode("latin1")

    # Sky.con (pre-dawn mist vs crisp May daylight)
    if is_predawn:
        sky_con = build_predawn_sky_con(level_id)
        view_dist = 460
    else:
        sky_con = v2_data["sky"].decode("latin1").replace("slovenia_golovec_v2", level_id).encode("latin1")
        view_dist = 950

    # Tickets & respawn wave timing
    if is_breakthrough:
        tickets = [(16, 1, 260), (16, 2, 180), (32, 1, 380), (32, 2, 260), (64, 1, 550), (64, 2, 380), (128, 1, 60), (128, 2, 45)]
        ai_wave = 5
    else:
        tickets = [(16, 1, 220), (16, 2, 220), (32, 1, 320), (32, 2, 320), (64, 1, 460), (64, 2, 460), (128, 1, 50), (128, 2, 50)]
        ai_wave = 6

    init_lines = [
        f"rem *** {variant['display_name']} (Forgotten Hope 2) ***",
        "if v_arg1 == BF2Editor",
        "",
        "run Heightdata.con",
        "LevelSettings.InitWorld",
        "run Terrain.con BF2Editor",
        "run StaticObjects.con BF2Editor",
        "run Sounds.con",
        "run Sky.con BF2Editor",
        "run Editor/GamePlayObjects.con host",
        "UndergrowthEditable.create",
        f"Undergrowth.load Levels\\{level_id}\\",
        "run Overgrowth/Overgrowth.con",
        "Overgrowth.editorEnable 1",
        "run AmbientObjects.con BF2Editor",
        "run Water.con",
        "",
        "else",
        "",
        "run Heightdata.con",
        "run Terrain.con v_arg2",
        "run Sky.con v_arg2",
        "run CompiledRoads.con",
        "run Sounds.con",
        "run tmp.con v_arg1",
        f"Undergrowth.load Levels\\{level_id}\\",
        "run Overgrowth/Overgrowth.con",
        "run Overgrowth/OvergrowthCollision.con",
        "run AmbientObjects.con",
        "run Water.con",
        "",
        "endIf",
        "",
        "rem *** Team 1 = Yugoslav Partisans / JA (NOVJ), Team 2 = Axis Ljubljana Rearguard ***",
        'gameLogic.setTeamName 1 "RU"',
        'gameLogic.setTeamName 2 "DE"',
        "",
        'gameLogic.setTeamLanguage 1 "FH2Russian"',
        'gameLogic.setTeamLanguage 2 "FH2German"',
        "",
        'gameLogic.setTeamFlag 0 "flag_neutral"',
        'gameLogic.setTeamFlag 1 "flag_ru"',
        'gameLogic.setTeamFlag 2 "flag_de"',
        "",
    ]
    for slot, k1, s1, _ in team1_kits:
        _, k2, s2, _ = team2_kits[slot]
        init_lines.append(f'gameLogic.setKit 1 {slot} "{k1}" "{s1}"')
        init_lines.append(f'gameLogic.setKit 2 {slot} "{k2}" "{s2}"')
    init_lines += [
        "",
        "gameLogic.setBeforeSpawnCamera 0/335.0/0 0/-14/0",
        "",
        "if v_arg1 == BF2Editor",
        'LevelSettings.CustomTextureSuffix ""',
        "else",
        'texturemanager.customTextureSuffix ""',
        "endIf",
        "",
        f"GameLogic.MaximumLevelViewDistance {view_dist}",
        "",
    ]
    for sz, team, count in tickets:
        init_lines.append(f"gameLogic.setDefaultNumberOfTicketsEx {sz} {team} {count}")
    init_lines += [
        f"gameLogic.setDefaultTimeToNextAIWave {ai_wave}",
        "gameLogic.setTicketLossAtEndPerMin 250",
        "gameLogic.setTicketLossPerMin 1 10",
        "gameLogic.setTicketLossPerMin 2 10",
        "",
        "renderer.globalStaticMeshLodDistanceScale 1",
        "renderer.globalBundleMeshLodDistanceScale 1",
        "renderer.globalSkinnedMeshLodDistanceScale 1",
        "",
    ]
    init_con = ("\r\n".join(init_lines)).encode("latin1")

    # GameplayObjects.con — infantry-first May 1945 Ljubljana force mix
    gpo = [
        f"rem *** {variant['display_name']} ***",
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

    def add_spawner(sp_name: str, cp_id: int, v1: str, v2: str, x: float, z: float, yaw: float = 0.0, water: bool = False):
        assert v1.lower() in templates, f"Missing team1 template: {v1}"
        assert v2.lower() in templates, f"Missing team2 template: {v2}"
        y = SEA_WATER_LEVEL + 0.35 if water else sample_h(x, z) + 0.35
        if not water:
            assert y >= SEA_WATER_LEVEL + 0.65, f"Spawner {sp_name} too close to water: {y:.2f}m"
        gpo.extend([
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
            f"Object.absolutePosition {x:.3f}/{y:.3f}/{z:.3f}",
            f"Object.rotation {yaw:.1f}/0.0/0.0",
            f"Object.setControlPointId {cp_id}",
            "Object.layer 1",
            "",
        ])

    # CP 1 — Golovec Ridge (Partisan HQ): 1 light Stuart tank (Yugoslav 1st Tank Brigade), Bren carrier, scout car, mortar
    add_spawner("WW2_HQ_LightTank",     1, "m3a1_stuart",            "hetzer_1945",     -136.0, -668.0,  15.0)
    add_spawner("WW2_HQ_Carrier",       1, "universalcarrier_bren",  "sdkfz251_d",      -164.0, -668.0,  15.0)
    add_spawner("WW2_HQ_Jeep",          1, "willysmb_us",            "kubelwagen",      -132.0, -692.0,   0.0)
    add_spawner("WW2_HQ_Scout",         1, "ba_64m",                 "bmw_r75",         -168.0, -692.0,   0.0)
    add_spawner("WW2_HQ_Mortar",        1, "3inchmortar",            "81mm_mortar_m1",  -124.0, -682.0,   0.0)

    # CP 2 — Zadvor Zica Bunker Line: MG42 nest, PaK 40 / ZiS-3, transport truck
    add_spawner("WW2_Zadvor_MG",        2, "maxim_mg_sandbag",       "mg42_lafette",     326.0, -552.0, 175.0)
    add_spawner("WW2_Zadvor_AT",        2, "zis3_static",            "pak40_static",     368.0, -532.0, 170.0)
    add_spawner("WW2_Zadvor_Truck",     2, "studebaker_us6",         "opelblitz_flak38", 348.0, -512.0,  10.0)

    # CP 3 — Zadvor Bridge: MG42 defense, PaK 40 / ZiS-3, jeep/Kubelwagen
    add_spawner("WW2_Bridge_MG",        3, "maxim_mg_sandbag",       "mg42_bipod",       324.0, -158.0, 160.0)
    add_spawner("WW2_Bridge_AT",        3, "zis3_static",            "pak40_static",     340.0, -124.0,  12.0)
    add_spawner("WW2_Bridge_Jeep",      3, "willysmb_us",            "kubelwagen",       326.0, -148.0,  12.0)

    # CP 4 — Papirnica Vevce (Paper Mill Strongpoint): MG42 overwatch, scout car, AA
    add_spawner("WW2_Vevce_MG",         4, "maxim_mg_sandbag",       "mg42_lafette",      86.0,  428.0, 195.0)
    add_spawner("WW2_Vevce_Scout",      4, "ba_64m",                 "bmw_r75",          102.0,  428.0,   0.0)
    add_spawner("WW2_Vevce_AA",         4, "zis3_static",            "flakvierling38",   122.0,  450.0, 180.0)

    # CP 5 — Grad Fuzine (Axis Command & Mortar Battery): Mortar battery, MG42, PaK 40, Kubelwagen
    add_spawner("WW2_Grad_Mortar",      5, "3inchmortar",            "81mm_mortar_m1",  -164.0,  536.0, 185.0)
    add_spawner("WW2_Grad_MG",          5, "maxim_mg_sandbag",       "mg42_lafette",    -208.0,  526.0, 150.0)
    add_spawner("WW2_Grad_AT",          5, "zis3_static",            "pak40_static",    -198.0,  559.0, 180.0)
    add_spawner("WW2_Grad_Jeep",        5, "willysmb_us",            "kubelwagen",      -176.0,  540.0, 180.0)

    # CP 6 — Fuzine North Bank (Axis Retreat Corridor): 1 light Hetzer, Sd.Kfz. 251, OpelBlitz Flak, Flakvierling 38
    add_spawner("WW2_Axis_Hetzer",      6, "m3a1_stuart",            "hetzer_1945",     -104.0,  798.0, 180.0)
    add_spawner("WW2_Axis_APC",         6, "universalcarrier_bren",  "sdkfz251_d",      -134.0,  798.0, 180.0)
    add_spawner("WW2_Axis_Truck",       6, "studebaker_us6",         "opelblitz_flak38", -96.0,  824.0, 180.0)
    add_spawner("WW2_Axis_AA",          6, "zis3_static",            "flakvierling38",  -142.0,  824.0, 180.0)

    # Ljubljanica River flanking boats (water level)
    add_spawner("WW2_Boat_Grad",        5, "sturmboot39", "sturmboot39", -240.0, 586.0, 90.0, water=True)
    add_spawner("WW2_Boat_Zadvor",      3, "sturmboot39", "sturmboot39",  370.0, -76.0, 12.0, water=True)

    # WWII Weapon Pickup Crates at bunkers & key strongpoints
    add_spawner("WW2_Pickup_HQ_SMG",       1, "BW_PickUpAssaultStenMK2", "GW_PickUpAssaultG43",     -146.0, -674.0, 0.0)
    add_spawner("WW2_Pickup_HQ_MG",        1, "BW_PickUpSupportBrenMK2", "GE_PickUpMG42Lafette",    -156.0, -674.0, 0.0)
    add_spawner("WW2_Pickup_Zadvor_MG",    2, "BW_PickUpSupportBrenMK2", "GE_PickUpMG42Lafette",     354.0, -526.0, 0.0)
    add_spawner("WW2_Pickup_Zadvor_AT",    2, "BW_PickUpAntitankPiat",   "GW_PickUpPanzerfaust60m",  364.0, -526.0, 0.0)
    add_spawner("WW2_Pickup_Bridge_CQB",   3, "RE_PickUpAssaultPPSh41",  "GW_PickUpPanzerfaust60m",  334.0, -138.0, 0.0)
    add_spawner("WW2_Pickup_Vevce_Sniper", 4, "RE_PickUpSniper",         "GW_PickUpSniperK98Late",   106.0,  444.0, 0.0)
    add_spawner("WW2_Pickup_Vevce_CQB",    4, "BW_PickUpAssaultStenMK2", "GW_PickUpAssaultStG44",    114.0,  436.0, 0.0)
    add_spawner("WW2_Pickup_Grad_CQB",     5, "RE_PickUpAssaultPPSh41",  "GW_PickUpAssaultStG44",   -184.0,  549.0, 0.0)
    add_spawner("WW2_Pickup_Grad_Sniper",  5, "RE_PickUpSniper",         "GW_PickUpSniperK98Late",  -194.0,  541.0, 0.0)
    add_spawner("WW2_Pickup_AxisHQ_AT",    6, "BW_PickUpAntitankPiat",   "GW_PickUpPanzerfaust60m", -116.0,  806.0, 0.0)

    # Control Points
    for cp_id, cp_key, label, wx, wz, team in cps:
        wy = sample_h(wx, wz)
        gpo.extend([
            f"ObjectTemplate.create ControlPoint {cp_key}",
            f"ObjectTemplate.activeSafe ControlPoint {cp_key}",
            'ObjectTemplate.modifiedByUser "ww2"',
            "ObjectTemplate.setNetworkableInfo ControlPointInfo",
            "ObjectTemplate.isNotSaveable 1",
            "ObjectTemplate.hasMobilePhysics 0",
            "ObjectTemplate.hasCollisionPhysics 1",
            "ObjectTemplate.physicsType Mesh",
            "ObjectTemplate.geometry flagpole",
            f"ObjectTemplate.controlPointId {cp_id}",
            f"ObjectTemplate.setControlPointName {cp_key}",
            "ObjectTemplate.radius 12",
            f"ObjectTemplate.team {team}",
            f"ObjectTemplate.areaValueTeam1 {34 if team == 1 else 25}",
            f"ObjectTemplate.areaValueTeam2 {34 if team == 2 else 25}",
            "ObjectTemplate.timeToGetControl 15",
            "ObjectTemplate.timeToLoseControl 15",
            "ObjectTemplate.unableToChangeTeam 0",
            "ObjectTemplate.onlyTakeableByTeam 0",
            "ObjectTemplate.hoistMinMax 0.2/0.9",
            "ObjectTemplate.flagTemplateTeam0 flag_neutral",
            "ObjectTemplate.flagTemplateTeam1 flag_ru",
            "ObjectTemplate.flagTemplateTeam2 flag_de",
            "",
            f"Object.create {cp_key}",
            f"Object.absolutePosition {wx:.3f}/{wy:.3f}/{wz:.3f}",
            "Object.rotation 0.0/0.0/0.0",
            "Object.layer 1",
            "",
        ])

    # 6 dry infantry spawn points per CP (36 total)
    for cp_id, cp_key, label, wx, wz, team in cps:
        for s_idx in range(6):
            ang = math.radians(s_idx * 60.0)
            sx = wx + 8.0 * math.cos(ang)
            sz = wz + 8.0 * math.sin(ang)
            sy = sample_h(sx, sz) + 0.15
            if sy < SEA_WATER_LEVEL + 0.4:
                sx, sz, sy = wx, wz, sample_h(wx, wz) + 0.15
            sp_id = f"{cp_key}_spawn_{s_idx + 1}"
            gpo.extend([
                f"ObjectTemplate.create SpawnPoint {sp_id}",
                f"ObjectTemplate.activeSafe SpawnPoint {sp_id}",
                "ObjectTemplate.isNotSaveable 1",
                f"ObjectTemplate.setControlPointId {cp_id}",
                "ObjectTemplate.setEnterOnSpawn 0",
                "ObjectTemplate.setScatterSpawnPositions 1",
                "",
                f"Object.create {sp_id}",
                f"Object.absolutePosition {sx:.3f}/{sy:.3f}/{sz:.3f}",
                "Object.rotation 0.0/0.0/0.0",
                f"Object.setControlPointId {cp_id}",
                "Object.layer 1",
                "",
            ])

    gpo.append("endIf\r\n")
    gpo_bytes = ("\r\n".join(gpo)).encode("latin1")

    # Stock FH2 AI.ai & StrategicAreas.ai (reflecting variant's starting ownership!)
    ai_view = 220 if is_predawn else 260
    ai_ai = (
        "rem ************** LEVEL SPECIFIC AI SETTINGS ***************************\r\n"
        "\r\n"
        f"aiSettings.setViewDistance {ai_view}\r\n"
        "\r\n"
        "ai.init 2\r\n"
        "\r\n"
        "aiPathfinding.setActiveMap Infantry\r\n"
        "aiPathfinding.map.maxSlope 43\r\n"
        "aiPathfinding.map.addVehicleForClusterCost Infantery\r\n"
        "\r\n"
        "aiPathfinding.setActiveMap Vehicle\r\n"
        "aiPathfinding.map.maxSlope 45\r\n"
        "aiPathfinding.map.addVehicleForClusterCost Tank\r\n"
        "aiPathfinding.map.addVehicleForClusterCost ArmedCar\r\n"
    ).encode("latin1")

    nbr_map = {1: [2, 5], 2: [1, 3], 3: [2, 4], 4: [3, 5, 6], 5: [1, 4, 6], 6: [4, 5]}
    key_by_id = {c[0]: c[1] for c in cps}
    sa_lines = ["rem *** Create strategic areas ***"]
    for cp_id, cp_key, _, _, _, _ in cps:
        sa_lines.append(f"aiStrategicArea.createFromControlPoint {cp_key} {500 + cp_id} 50")
        sa_lines.append("aiStrategicArea.layer 6")
        sa_lines.append("")
    for cp_id, cp_key, _, wx, wz, team in cps:
        wy = sample_h(wx, wz) + 0.1
        sa_lines.append(f"aiStrategicArea.setActive {cp_key}")
        for nid in nbr_map[cp_id]:
            sa_lines.append(f"AIStrategicArea.addNeighbour {key_by_id[nid]}")
        sa_lines.append("aiStrategicArea.addObjectTypeFlag ControlPoint")
        sa_lines.append(f"AIStrategicArea.setOrderPosition Infantry {wx:.2f}/{wy:.2f}/{wz:.2f}")
        sa_lines.append(f"AIStrategicArea.setOrderPosition Vehicle {wx + 4.0:.2f}/{sample_h(wx + 4.0, wz):.2f}/{wz:.2f}")
        sa_lines.append(f"aiStrategicArea.setSide {team}")
        sa_lines.append("aiStrategicArea.vehicleSearchRadius 14.0")
        sa_lines.append("")
    for bwx, bwy, bwz, a_id, b_id in [
        (-232.0, 272.65, 576.8, 5, 6),
        (-97.4,  273.75, 591.0, 5, 4),
        (358.0,  272.45, -72.0, 3, 4),
    ]:
        sa_lines.append(f"aiStrategicArea.addWayPoint {bwx:.2f}/{bwy:.2f}/{bwz:.2f} Infantry {key_by_id[a_id]} {key_by_id[b_id]}")
        sa_lines.append(f"aiStrategicArea.addWayPoint {bwx:.2f}/{bwy:.2f}/{bwz:.2f} Vehicle {key_by_id[a_id]} {key_by_id[b_id]}")
    sa_bytes = ("\r\n".join(sa_lines) + "\r\n").encode("latin1")

    ww2_terrain = v2_data["terrain"].replace("slovenia_golovec_v2", level_id).encode("latin1")

    # Pack server.zip (rewriting ALL text references from slovenia_golovec_v2 -> level_id!)
    out_srv = os.path.join(out_dir, "server.zip")
    skip_exact = {
        "init.con", "init.con.bak", "tmp.con", "clientarchives.con", "staticobjects.con",
        "sky.con", "terrain.con", "gameplayobjects.con", "ai/ai.ai", "ai/strategicareas.ai",
    }
    with zipfile.ZipFile(V2_SRV, "r") as zin, zipfile.ZipFile(out_srv, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        seen = set()
        for item in zin.infolist():
            low = item.filename.lower().replace("\\", "/")
            if low in skip_exact or low.startswith("gamemodes/") or low in seen:
                continue
            seen.add(low)
            raw = zin.read(item.filename)
            if low.endswith((".con", ".ai", ".cfg", ".tai")):
                raw = raw.decode("latin1").replace("slovenia_golovec_v2", level_id).encode("latin1")
            zout.writestr(item, raw)
        zout.writestr("Init.con", init_con)
        zout.writestr("tmp.con", tmp_con)
        zout.writestr("ClientArchives.con", client_archives_con)
        zout.writestr("StaticObjects.con", ww2_so.encode("latin1"))
        zout.writestr("Sky.con", sky_con)
        zout.writestr("Terrain.con", ww2_terrain)
        zout.writestr("GameplayObjects.con", gpo_bytes)
        zout.writestr("ai/AI.ai", ai_ai)
        zout.writestr("AI/StrategicAreas.ai", sa_bytes)
        for mode in ("gpm_cq", "gpm_coop", "sp1"):
            for sz in ("16", "32", "64"):
                zout.writestr(f"GameModes/{mode}/{sz}/GamePlayObjects.con", gpo_bytes)
                if mode in ("gpm_coop", "sp1"):
                    zout.writestr(f"GameModes/{mode}/{sz}/AI/StrategicAreas.ai", sa_bytes)

    # Repack client.zip rewriting all .con/.cfg/.tai references from slovenia_golovec_v2 -> level_id
    # and excluding server-only scripts (init.con, sky.con, terrain.con) so client.zip never shadows WWII configs.
    out_cli = os.path.join(out_dir, "client.zip")
    cli_skip = {"init.con", "sky.con", "terrain.con"}
    with zipfile.ZipFile(V2_CLI, "r") as zin, zipfile.ZipFile(out_cli, "w", compression=zipfile.ZIP_STORED) as zout:
        seen_c = set()
        for item in zin.infolist():
            low = item.filename.lower().replace("\\", "/")
            if low in cli_skip or low in seen_c:
                continue
            seen_c.add(low)
            raw = zin.read(item.filename)
            if low.endswith((".con", ".cfg", ".tai")):
                raw = raw.decode("latin1").replace("slovenia_golovec_v2", level_id).encode("latin1")
            zout.writestr(item, raw)

    # Info/*.desc, loadmap.png, menumaps, and UTF-16LE localization
    mode_label = "Breakthrough" if is_breakthrough else "Conquest"
    desc_xml = f"""<map>
	<name> {xml_escape(variant['display_name'])} </name>
	<briefing locid="LOADINGSCREEN_MAPDESCRIPTION_{level_id}">{xml_escape(variant['briefing'])}</briefing>
	<music> common/sound/menu/music/a_snipers_war.ogg </music>
	<modes>
		<mode type="gpm_cq">
			<maptype ai="1" players="16" type="headon" locid="GAMEMODE_DESCRIPTION_headon">{mode_label} - Golovec &amp; Ljubljanica</maptype>
			<maptype ai="1" players="32" type="headon" locid="GAMEMODE_DESCRIPTION_headon">{mode_label} - Golovec &amp; Ljubljanica</maptype>
			<maptype ai="1" players="64" type="headon" locid="GAMEMODE_DESCRIPTION_headon">{mode_label} - Golovec &amp; Ljubljanica</maptype>
		</mode>
		<mode type="gpm_coop">
			<maptype ai="1" players="16" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Co-Op {mode_label}: Partisans vs Axis</maptype>
			<maptype ai="1" players="32" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Co-Op {mode_label}: Partisans vs Axis</maptype>
			<maptype ai="1" players="64" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Co-Op {mode_label}: Partisans vs Axis</maptype>
		</mode>
		<mode type="sp1">
			<maptype ai="1" players="16" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Singleplayer {mode_label}: Partisans vs Axis</maptype>
			<maptype ai="1" players="32" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Singleplayer {mode_label}: Partisans vs Axis</maptype>
			<maptype ai="1" players="64" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Singleplayer {mode_label}: Partisans vs Axis</maptype>
		</mode>
	</modes>
</map>
"""
    with open(os.path.join(info_dir, f"{level_id}.desc"), "w") as f:
        f.write(desc_xml)

    v2_loadmap = os.path.join(V2_DIR, "Info", "loadmap.png")
    if not os.path.exists(v2_loadmap):
        v2_loadmap = os.path.join(V2_DIR, "Info", "gpm_cq_64_menumap.png")
    if os.path.exists(v2_loadmap):
        generate_ww2_loadmap(v2_loadmap, info_dir, cps, variant["banner_title"], variant["banner_sub"], variant["banner_legend"], is_predawn)
    else:
        with zipfile.ZipFile(V2_CLI, "r") as z:
            d = z.read("Hud/Minimap/ingameMap.dds")
            tmp_png = os.path.join(info_dir, "_base.png")
            Image.open(io.BytesIO(d)).save(tmp_png)
        generate_ww2_loadmap(tmp_png, info_dir, cps, variant["banner_title"], variant["banner_sub"], variant["banner_legend"], is_predawn)
        os.remove(tmp_png)

    write_utxt_localization(level_id, variant["display_name"], variant["briefing"], cps)

    # Generate FH2 mapdata.py (sequential Push chain for Breakthrough, balanced Conquest for Daylight)
    mapdata_path = os.path.join(out_dir, "mapdata.py")
    cp_hq = f"CP_64_{level_id}_partisan_hq"
    cp_zad = f"CP_64_{level_id}_zadvor"
    cp_br = f"CP_64_{level_id}_zadvor_bridge"
    cp_vev = f"CP_64_{level_id}_vevce_mill"
    cp_grad = f"CP_64_{level_id}_grad_fuzine"
    cp_ax = f"CP_64_{level_id}_axis_hq"

    if is_breakthrough:
        mapdata_src = f'''# -*- coding: utf-8 -*-
# pylint: disable=C0103,C0111,F0401
from game.plugins import (
    plugin,
    limitKit,
    ticketLoss,
    NCOrifleData,
    push,
    teamSPs,
    disableSPs,
)

kitlimits = [
    plugin(limitKit, team=1, slot=3, kit="RE_LMG_Limited", limit=0.15),
    plugin(limitKit, team=1, slot=5, kit="RE_AntitankAssault_faustnik_Limited", limit=0.20),
    plugin(limitKit, team=2, slot=1, kit="GW_SMGAssault_Limited", limit=0.15),
    plugin(limitKit, team=2, slot=3, kit="GW_LMG_MG42_Limited", limit=0.12),
    plugin(limitKit, team=2, slot=5, kit="GW_AntitankAssault60m_Limited", limit=0.20),
]

tickets_push = [plugin(ticketLoss, ticketLoss1=20, ticketLoss2=9999)]

push_chain = [
    plugin(
        push,
        source="{cp_hq}",
        target="{cp_zad}",
        attacker=1,
    ),
    plugin(
        push,
        source="{cp_zad}",
        target="{cp_br}",
        attacker=1,
    ),
    plugin(
        push,
        source="{cp_br}",
        target="{cp_vev}, {cp_grad}",
        attacker=1,
    ),
    plugin(
        push,
        source="{cp_vev}, {cp_grad}",
        target="{cp_ax}",
        attacker=1,
    ),
]

spawns = [plugin(teamSPs)]
disable_AI = [plugin(disableSPs)]

rifleNCO = [
    plugin(
        NCOrifleData,
        kits=("RE_NCO", "GW_NCO"),
        soldiers=("re_nco_soldier_telogrieka", "gcwhcamo_nco"),
    ),
]

gpm_cq = {{
    16: tickets_push + kitlimits + rifleNCO + push_chain + spawns,
    32: tickets_push + kitlimits + rifleNCO + push_chain + spawns,
    64: tickets_push + kitlimits + rifleNCO + push_chain + spawns,
}}

gpm_coop = {{
    16: tickets_push + rifleNCO + push_chain + spawns + disable_AI,
    32: tickets_push + rifleNCO + push_chain + spawns + disable_AI,
    64: tickets_push + rifleNCO + push_chain + spawns + disable_AI,
}}

sp1 = gpm_coop
sp2 = gpm_coop
sp3 = gpm_coop
'''
    else:
        mapdata_src = '''# -*- coding: utf-8 -*-
# pylint: disable=C0103,C0111,F0401
from game.plugins import (
    plugin,
    limitKit,
    ticketLoss,
    NCOrifleData,
)

kitlimits = [
    plugin(limitKit, team=1, slot=3, kit="RE_LMG_Limited", limit=0.15),
    plugin(limitKit, team=1, slot=5, kit="RE_AntitankAssault_faustnik_Limited", limit=0.20),
    plugin(limitKit, team=2, slot=1, kit="GW_SMGAssault_Limited", limit=0.15),
    plugin(limitKit, team=2, slot=3, kit="GW_LMG_MG42_Limited", limit=0.12),
    plugin(limitKit, team=2, slot=5, kit="GW_AntitankAssault60m_Limited", limit=0.20),
]

tickets_cq = [plugin(ticketLoss, ticketLoss1=20, ticketLoss2=20)]

rifleNCO = [
    plugin(
        NCOrifleData,
        kits=("RE_NCO", "GW_NCO"),
        soldiers=("re_nco_soldier_telogrieka", "gcwhcamo_nco"),
    ),
]

gpm_cq = {
    16: tickets_cq + kitlimits + rifleNCO,
    32: tickets_cq + kitlimits + rifleNCO,
    64: tickets_cq + kitlimits + rifleNCO,
}

gpm_coop = {
    16: tickets_cq + rifleNCO,
    32: tickets_cq + rifleNCO,
    64: tickets_cq + rifleNCO,
}

sp1 = gpm_coop
sp2 = gpm_coop
sp3 = gpm_coop
'''
    with open(mapdata_path, "w") as f:
        f.write(mapdata_src)
    print(f"   Wrote FH2 mapdata.py: {mapdata_path}")

    # Deploy into FH2 levels folder
    os.makedirs(os.path.join(deploy_dir, "info"), exist_ok=True)
    shutil.copy2(out_srv, os.path.join(deploy_dir, "server.zip"))
    shutil.copy2(out_cli, os.path.join(deploy_dir, "client.zip"))
    shutil.copy2(custom_cli, os.path.join(deploy_dir, "custom_client.zip"))
    shutil.copy2(custom_menu, os.path.join(deploy_dir, "custom_menu_client.zip"))
    shutil.copy2(mapdata_path, os.path.join(deploy_dir, "mapdata.py"))
    for fn in os.listdir(info_dir):
        shutil.copy2(os.path.join(info_dir, fn), os.path.join(deploy_dir, "info", fn))
    print(f"   Deployed -> {deploy_dir}")


def main():
    print("Indexing FH2 + BF2 mounted server templates...")
    templates, incs = find_mounted_template_names()
    print(f"Indexed {len(templates)} templates and {len(incs)} .inc files")

    with zipfile.ZipFile(V2_SRV, "r") as z:
        v2_data = {
            "hp": np.frombuffer(z.read("HeightmapPrimary.raw"), dtype=np.uint16).reshape(1025, 1025) * 0.01,
            "so": z.read("StaticObjects.con").decode("latin1"),
            "sky": z.read("Sky.con"),
            "terrain": z.read("Terrain.con").decode("latin1"),
        }

    variants = [
        {
            "level_id": "slovenia_golovec_ww2",
            "display_name": "Ljubljana, May 1945: Breakthrough at Golovec (Pre-Dawn)",
            "briefing": (
                "May 7-9, 1945, 03:30 AM, southeastern Ljubljana. Units of the 7th Slovenian Corps "
                "(Gubceva and Levstikova brigades) and the 29th Herzegovinian Division launch the final "
                "pre-dawn breakthrough from Golovec Ridge against the fortified Zica barbed-wire and "
                "bunker ring held by the Axis Ljubljana rearguard (Wehrmacht/SS-Police). Breach the "
                "Zadvor bunkers, storm Papirnica Vevce and Grad Fuzine, and sever the northern retreat "
                "across the Ljubljanica bridges."
            ),
            "banner_title": "LJUBLJANA, MAY 1945: BREAKTHROUGH AT GOLOVEC",
            "banner_sub": "May 9, 1945 (03:30 AM Pre-Dawn)  |  7th Slovenian Corps & 29th Div.  vs  Axis Rearguard",
            "banner_legend": "PARTISANS: 1 Flag (Golovec HQ, higher tickets)   |   AXIS: 5 Fortified Flags (Zica Bunkers & Bridges)",
            "is_predawn": True,
            "is_breakthrough": True,
        },
        {
            "level_id": "slovenia_golovec_ww2_day",
            "display_name": "Ljubljana, May 1945: Golovec & Ljubljanica (Daylight)",
            "briefing": (
                "May 8, 1945, daylight battle across southeastern Ljubljana. Yugoslav Partisan forces "
                "(7th Slovenian Corps and 29th Herzegovinian Division) clash with the Axis Ljubljana "
                "rearguard across the 30 km Zica barbed-wire and bunker perimeter spanning Golovec, "
                "Zadvor, Papirnica Vevce, Grad Fuzine, and the three Ljubljanica bridges. "
                "Balanced Head-On Conquest on authentic 1:1 GURS LiDAR terrain."
            ),
            "banner_title": "LJUBLJANA, MAY 1945: GOLOVEC & LJUBLJANICA",
            "banner_sub": "May 8, 1945 (Daylight Conquest)  |  Yugoslav Partisans (NOVJ)  vs  Axis Rearguard",
            "banner_legend": "BALANCED CONQUEST: Golovec HQ (NOVJ)  |  Zica Bunkers, Vevce, Grad Fuzine  |  Fuzine North Bank (Axis)",
            "is_predawn": False,
            "is_breakthrough": False,
        },
    ]

    for v in variants:
        build_variant(v, templates, incs, v2_data)

    launcher = "/media/ator/Tera/Bf2/launch_slovenia_ww2.sh"
    with open(launcher, "w") as f:
        f.write("""#!/usr/bin/env bash
set -euo pipefail
export WINEPREFIX="${WINEPREFIX:-/media/ator/Tera/Bf2/wineprefix}"
export TMPDIR="${TMPDIR:-/media/ator/Tera/Bf2/tmp}"
export WINEDEBUG=-all
cd "/media/ator/Tera/Bf2/FH2_Standalone"
exec wine BF2.exe +modPath mods/fh2 +menu 1 +fullscreen 0 +szx 1280 +szy 720 "$@"
""")
    os.chmod(launcher, 0o755)
    print(f"\nDONE! Built and deployed both May 1945 levels. Launcher: {launcher}")


if __name__ == "__main__":
    main()
