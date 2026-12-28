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
from ww2_osm_buildings import WW2_CATALOG, generate_ww2_osm_buildings
from ww2_engine_roads import (
    SURFACE_SPECS,
    _resample_polyline,
    WW2_BRIDGES,
    build_ww2_compiled_roads,
    extract_rail_siding_spots,
    extract_ww2_road_network,
    generate_ww2_bridge_statics,
    grade_bridge_approaches_and_roads,
    make_height_sampler,
    prune_trees_on_roads,
)
from ww2_terrain_patch import (
    build_ww2_terrain_assets,
    clean_visual_vegetation,
    rebake_ww2_lightmaps,
)
from ww2_skydome import build_ljubljana_skydome_dds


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


def _recolor_cloth_to_partisan_olive(img_rgba: Image.Image, has_skin: bool = False) -> np.ndarray:
    """Shift Soviet yellow-khaki cloth to May 1945 Yugoslav Partisan olive-drab / grey-green wool."""
    arr = np.array(img_rgba.convert("RGBA"), dtype=np.float32)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    max_rgb = np.maximum(np.maximum(r, g), b)
    cloth = (r > b + 6.0) & (max_rgb >= 28.0)
    if has_skin:
        skin = (r - g > 14.0) & (r > 82.0)
        cloth = cloth & (~skin)

    # Cool Yugoslav Partisan olive-drab wool (dampens yellow-tan R, boosts olive G, balances B)
    r_new = np.clip(0.70 * r + 0.14 * g, 0.0, 255.0)
    g_new = np.clip(0.92 * g + 0.12 * r, 0.0, 255.0)
    b_new = np.clip(0.88 * b + 0.16 * g, 0.0, 255.0)

    arr[:, :, 0] = np.where(cloth, r_new, r)
    arr[:, :, 1] = np.where(cloth, g_new, g)
    arr[:, :, 2] = np.where(cloth, b_new, b)
    return arr.astype(np.uint8)


def build_custom_flag_archives(out_dir: str, sky_dds: bytes):
    """Build per-level custom_client.zip (flags, Partisan uniforms, 360 mountain skydome) & custom_menu_client.zip."""
    with zipfile.ZipFile(os.path.join(FH2_MOD, "objects_statics_client_common.zip"), "r") as z:
        flag4_base = np.array(Image.open(io.BytesIO(z.read("StaticObjects/common/textures/flag4_c.dds"))).convert("RGBA"))
        flag2_base = np.array(Image.open(io.BytesIO(z.read("StaticObjects/common/textures/flag2_c.dds"))).convert("RGBA"))

    flag4_mod = flag4_base.copy()
    flag4_mod[0:288, :, :] = np.array(make_partisan_flag_image(512, 288, cloth_shade=True))
    flag2_mod = flag2_base.copy()
    flag2_mod[0:288, :, :] = np.array(make_axis_balkenkreuz_image(512, 288, cloth_shade=True))

    # Recolor May 1945 Partisan 3P uniform (ru_late_c.dds) & 1P sleeves (ru_1p_c.dds)
    with zipfile.ZipFile(os.path.join(FH2_MOD, "objects_client_soldiers_2.zip"), "r") as zs2:
        ru_late_im = Image.open(io.BytesIO(zs2.read("Soldiers/RE/Textures/ru_late_c.dds"))).convert("RGBA")
        ru_1p_im = Image.open(io.BytesIO(zs2.read("Soldiers/RE/Textures/ru_1p_c.dds"))).convert("RGBA")
    yu_late_rgba = _recolor_cloth_to_partisan_olive(ru_late_im, has_skin=False)
    yu_1p_rgba = _recolor_cloth_to_partisan_olive(ru_1p_im, has_skin=True)

    custom_cli_path = os.path.join(out_dir, "custom_client.zip")
    with zipfile.ZipFile(custom_cli_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("staticobjects/common/textures/flag4_c.dds", make_dxt5_dds(flag4_mod))
        z.writestr("staticobjects/common/textures/flag2_c.dds", make_dxt5_dds(flag2_mod))
        z.writestr("soldiers/re/textures/ru_late_c.dds", make_dxt5_dds(yu_late_rgba))
        z.writestr("soldiers/re/textures/ru_1p_c.dds", make_dxt5_dds(yu_1p_rgba))
        z.writestr("textures/sky/slovenia_sky.dds", sky_dds)

    yu_96 = make_bgra8888_dds(make_partisan_flag_image(96, 96, cloth_shade=False))
    ax_96 = make_bgra8888_dds(make_axis_balkenkreuz_image(96, 96, cloth_shade=False))
    yu_64 = make_bgra8888_dds(make_partisan_flag_image(64, 64, cloth_shade=False))
    ax_64 = make_bgra8888_dds(make_axis_balkenkreuz_image(64, 64, cloth_shade=False))

    custom_menu_path = os.path.join(out_dir, "custom_menu_client.zip")
    with zipfile.ZipFile(custom_menu_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for team_code, b96, b64 in (("YU", yu_96, yu_64), ("RU", yu_96, yu_64), ("DE", ax_96, ax_64)):
            z.writestr(f"HUD/Texture/Ingame/Flags/Icons/Hud/Score/{team_code}/scoreBoard_Flag.dds", b96)
            for name in ("miniMap_CP.dds", "miniMap_CPBase.dds", "miniMap_Flag.dds"):
                z.writestr(f"HUD/Texture/Ingame/Flags/Icons/Minimap/{team_code}/{name}", b64)
        for name in ("miniMap_CP.dds", "miniMap_CPBase.dds"):
            z.writestr(f"Nametag/YU/{name}", yu_64)
        # Copy Polish commorose icons into YU so custom team "YU" has complete HUD commorose assets
        with zipfile.ZipFile(os.path.join(FH2_MOD, "menu_client.zip"), "r") as zm:
            for n in zm.namelist():
                nl = n.lower().replace("\\", "/")
                if nl.startswith("hud/texture/ingame/communication/fh2rose/pl/"):
                    z.writestr("HUD/Texture/Ingame/Communication/FH2Rose/yu/" + os.path.basename(n), zm.read(n))

    return custom_cli_path, custom_menu_path


def build_yu_kit_includes(team1_kits: list[tuple[int, str, str, str, str]]) -> dict[str, bytes]:
    """Create level-local YU_*.inc kit wrappers inside server.zip with Yugoslav HUD kit names."""
    out: dict[str, bytes] = {}
    items = [(k, inc) for _, k, _, inc, _ in team1_kits] + [("YU_NCO_rifle", "Kits/YU/YU_NCO_rifle.inc")]
    with zipfile.ZipFile(os.path.join(FH2_MOD, "objects_server.zip"), "r") as zs:
        srv_map = {n.lower().replace("\\", "/"): n for n in zs.namelist()}
        for yu_kit, src_inc in items:
            src_re = "kits/re/re_" + yu_kit[3:].lower() + ".inc"
            txt = zs.read(srv_map[src_re]).decode("latin1")
            src_kit_name = "RE_" + yu_kit[3:]
            txt = re.sub(
                rf"ObjectTemplate\.create\s+Kit\s+{re.escape(src_kit_name)}\b",
                f"ObjectTemplate.create Kit {yu_kit}",
                txt,
                flags=re.I,
            )
            txt = re.sub(
                r"include\s+\.\./geoms\.con",
                "include ../../objects/Kits/geoms.con",
                txt,
                flags=re.I,
            )
            txt = re.sub(
                r'ObjectTemplate\.vehicleHud\.hudName\s+"[^"]+"',
                f'ObjectTemplate.vehicleHud.hudName\t\t"HUD_TEXT_MENU_SPAWN_KIT_{yu_kit.upper()}"',
                txt,
                flags=re.I,
            )
            out[src_inc] = txt.encode("latin1")
    return out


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
        "Skydome.skyTexture objects\\textures\\sky\\slovenia_sky\r\n"
        "Skydome.domeRotation 0\r\n"
        "Skydome.fadeCloudsDistances 320/460\r\n"
        "Skydome.cloudLerpFactors 0.65/0.7\r\n"
        "Skydome.flareTexture common\\textures\\sunflare\\Sunglow_32bit_Star\r\n"
        "Skydome.flareDirection -0.68/0.22/-0.70\r\n"
        "\r\n"
        "Renderer.fogColor 62.00/74.00/92.00\r\n"
        "Renderer.fogStartEndAndBase 30.00/420.00/1.00/0.72\r\n"
    ).encode("latin1")


def find_client_staticmeshes() -> set[str]:
    """Scan FH2 and BF2 client archives for available `.staticmesh` assets."""
    meshes = set()
    client_zips = [
        os.path.join(FH2_MOD, fn)
        for fn in sorted(os.listdir(FH2_MOD))
        if fn.startswith("objects_statics_client") and fn.endswith(".zip")
    ]
    bf2_cli = os.path.join(BF2_MOD, "Objects_client.zip")
    if os.path.exists(bf2_cli):
        client_zips.append(bf2_cli)
    for zp in client_zips:
        with zipfile.ZipFile(zp, "r") as z:
            for n in z.namelist():
                nl = n.lower().replace("\\", "/")
                if nl.endswith(".staticmesh"):
                    meshes.add(os.path.basename(nl)[:-11])
    return meshes


def build_ww2_ambient_objects(sample_h) -> bytes:
    """Clean May 1945 Ljubljana AmbientObjects.con (no off-map MHE Fuzine weir sounds)."""
    bird_spots = [
        (1, -220.0, -600.0),
        (2,   50.0, -550.0),
        (3, -400.0,  100.0),
        (4,  180.0,  220.0),
        (5, -150.0,  760.0),
    ]
    lines = ["rem *** May 1945 Ljubljana 3D Spatial Audio & Birds ***", ""]
    for tid, bx, bz in bird_spots:
        lines += [
            f"ObjectTemplate.create Trigger Trigger_birds{tid}",
            f"ObjectTemplate.activeSafe Trigger Trigger_birds{tid}",
            "ObjectTemplate.isNotSaveable 1",
            "ObjectTemplate.hasMobilePhysics 0",
            f"ObjectTemplate.triggerId {tid}",
            "ObjectTemplate.radius 22",
            "ObjectTemplate.events 10",
            "ObjectTemplate.chance 0.5",
            "ObjectTemplate.minimumTimeBetweenTriggering 30",
            "",
            f"ObjectTemplate.create AmbientEffectArea Trigger_birds{tid}_AmbientEffect_{tid}",
            f"ObjectTemplate.activeSafe AmbientEffectArea Trigger_birds{tid}_AmbientEffect_{tid}",
            "ObjectTemplate.isNotSaveable 1",
            "ObjectTemplate.hasMobilePhysics 0",
            "ObjectTemplate.radius 2",
            f"ObjectTemplate.triggerId {tid}",
            "ObjectTemplate.numNetworkedEffects 1",
            "ObjectTemplate.projectOnHeightmap 0",
            "ObjectTemplate.linkedEffectContainer e_dAmb_bird",
            "",
        ]
    lines.append("if v_arg1 == host")
    for tid, bx, bz in bird_spots:
        by = sample_h(bx, bz)
        lines += [
            f"   Object.create Trigger_birds{tid}",
            f"   Object.absolutePosition {bx:.3f}/{by:.3f}/{bz:.3f}",
            "   Object.layer 1",
            f"   Object.create Trigger_birds{tid}_AmbientEffect_{tid}",
            f"   Object.absolutePosition {bx:.3f}/{by + 12.0:.3f}/{bz:.3f}",
            "   Object.layer 1",
        ]
    lines += ["endIf", ""]

    sounds = [
        ("S_AmbientDefault",      "common/sound/levelambients/dragon_valley/dragon_valley_global_ambient.ogg", 0.75, None),
        ("S_River_Bridge_Mill",   "common/sound/levelambients/dragon_valley/small_river_1.ogg",   0.95, (-232.0, 271.50,  576.8)),
        ("S_River_Bridge_Vevce",  "common/sound/levelambients/dragon_valley/small_river_1.ogg",   0.95, ( -97.4, 271.50,  591.0)),
        ("S_River_Bridge_Zadvor", "common/sound/levelambients/dragon_valley/small_river_1.ogg",   0.95, ( 358.0, 271.50,  -72.0)),
        ("S_Vevce_PaperMill",     "common/sound/levelambients/dragon_valley/factory_ambient.ogg", 0.90, (-218.0, sample_h(-218.0, 350.0) + 1.0, 350.0)),
        ("S_Forest_Golovec_S",    "common/sound/levelambients/dragon_valley/forest_1.ogg",        0.95, (-200.0, sample_h(-200.0, -650.0) + 1.0, -650.0)),
        ("S_Forest_SvUrh",        "common/sound/levelambients/dragon_valley/forest_1.ogg",        0.90, (-852.0, sample_h(-852.0, -891.0) + 1.0, -891.0)),
        ("S_Town_Zadvor",         "common/sound/levelambients/dragon_valley/village_ambient.ogg", 0.90, ( 380.0, sample_h( 380.0, -450.0) + 1.0, -450.0)),
        ("S_Town_Vevce",          "common/sound/levelambients/dragon_valley/village_ambient.ogg", 0.90, (-160.0, sample_h(-160.0,  780.0) + 1.0,  780.0)),
    ]
    for sname, fname, vol, pos in sounds:
        lines += [
            f"ObjectTemplate.create Sound {sname}",
            f"ObjectTemplate.activeSafe Sound {sname}",
            "ObjectTemplate.isNotSaveable 1",
            f'ObjectTemplate.soundFilename "{fname}"',
            "ObjectTemplate.is3dSound 0",
            f"ObjectTemplate.volume {vol:.2f}",
        ]
        if pos is not None:
            lines.append(f"ObjectTemplate.position {pos[0]:.3f}/{pos[1]:.3f}/{pos[2]:.3f}")
        lines += [f"Sound.addTrigger {sname}", ""]

    return ("\r\n".join(lines) + "\r\n").encode("latin1")


def build_ww2_static_objects(
    v2_so: str,
    hp: np.ndarray,
    sample_h,
    templates: set[str],
    client_meshes: set[str],
    cp_positions: list[tuple[float, float]],
    spawner_positions: list[tuple[float, float]],
    roads: list[tuple[str, list[tuple[float, float]], bool]] | None = None,
    rail_siding_spots: list[tuple[float, float, float]] | None = None,
) -> tuple[str, list[tuple[float, float, float]], dict]:
    """
    Build 100% authentic May 1945 WWII Ljubljana StaticObjects.con:
      1. Keep ONLY bridges, rocks, fences (excluding old fake Grad Fuzine walls),
         remapped FH2 sandbags (`sandbg_6m`), anti-tank hedgehogs (`hedgehog`),
         and WWII wooden telegraph poles (`fh_cablepole_1arm`).
      2. Drop 100% of modern vanilla BF2 buildings, streetlights, towers,
         powerstation, dam truss, brickwalls, and fake Grad Fuzine Castle pieces.
      3. Generate ALL buildings directly from real `.osm_cache/osm_*.xml`
         footprints + 0.5m GURS `ndmp/` heights using verified non-snow WWII
         European FH2 building statics.
      4. Add SE Ljubljana 'Zica' fortifications (bunkers, barbed wire, mine signs,
         hedgehogs, dragon's teeth, sandbags), skipping any wire segment that
         would clip inside a placed building footprint.
    """
    static_remap = {
        "mi_sandbags_circle_half": "sandbg_6m",
        "concretebarrier": "hedgehog",
        "cablepole": "fh_cablepole_1arm",
    }
    for new_t in static_remap.values():
        assert new_t.lower() in templates, f"Missing FH2 static remap target: {new_t}"
        assert new_t.lower() in client_meshes, f"Missing client staticmesh for: {new_t}"

    # Drop 100% of modern vanilla BF2 buildings, streetlights, towers & fake castle/weir pieces
    drop_templates = {
        "office_building",
        "ch_house_modern_01",
        "ch_house_modern_01_v2",
        "ch_house_modern_02",
        "ch_house_modern_02_v2",
        "ch_house_modern_03",
        "constructhouse_01",
        "constructhouse_01_v2",
        "lrgfactorybuilding",
        "midfactorybuilding",
        "lrgstrgbuilding_01",
        "lrgstrgbuilding_02",
        "lrgstrgbuilding_03",
        "lrgstrgbuilding_04",
        "storage_shed",
        "gatehouse",
        "toolshed",
        "chimney_02",
        "silo_02",
        "oilscistern_01",
        "fueltank_01",
        "brickwall",
        "chpowerstation",
        "dam_ironbridge_part2",
        "lamp_post",
        "antennamast",
        "chateaux",
        "crete_castle_tower1",
        "crete_castle_tower2",
        "crete_castle_10m_gate",
        "crete_castle_10m",
        "mi_guard_tower_mech",
        "mi_guard_tower_us",
        "dock_ramp",
        "dock_straight_10m",
        "gate_boom",
        "boxesonpallet_01",
        "woodencrate_1m",
        # Replace old undersized V2 bridges with full-span zero-hole WWII bridges
        "lrg_stonebridge",
        "lrg_stonebridge_head",
        "woodsteel_bridge_segment",
        "woodsteel_bridge_head",
    }

    # Remove the 3 fake Grad Fuzine castle courtyard stonefence_10m walls from V2
    fake_castle_walls = [
        ("stonefence_10m", -264.0, 608.0),
        ("stonefence_10m", -246.0, 617.0),
        ("stonefence_10m", -237.0, 599.0),
    ]

    block_re = re.compile(
        r"Object\.create\s+(\S+)\s*\r?\n"
        r"Object\.absolutePosition\s+([-\d.]+)/([-\d.]+)/([-\d.]+)\s*\r?\n"
        r"Object\.rotation\s+([-\d.]+)/([-\d.]+)/([-\d.]+)\s*\r?\n"
        r"(?:Object\.layer\s+\S+\s*\r?\n?)?",
    )

    dropped_count = 0
    kept_non_bldg = 0
    regrounded_sandbags = 0
    regrounded_rocks = 0
    regrounded_poles = 0
    emitted_templates = set()

    def _rewrite_block(m: re.Match) -> str:
        nonlocal dropped_count, kept_non_bldg, regrounded_sandbags, regrounded_rocks, regrounded_poles
        tpl, xs, ys, zs, r0, r1, r2 = m.groups()
        ox, oy, oz = float(xs), float(ys), float(zs)
        tl = tpl.lower()

        if tl in drop_templates:
            dropped_count += 1
            return ""
        for rt, rx, rz in fake_castle_walls:
            if tl == rt and math.hypot(ox - rx, oz - rz) < 6.0:
                dropped_count += 1
                return ""

        new_tpl = static_remap.get(tl, tpl)
        new_y = oy
        if tl == "mi_sandbags_circle_half":
            new_y = sample_h(ox, oz)
            regrounded_sandbags += 1
        elif tl == "cablepole":
            new_y = sample_h(ox, oz) - 0.60
            regrounded_poles += 1
        elif tl == "rock2m":
            ty = sample_h(ox, oz)
            if oy - 0.85 > ty + 0.25:
                new_y = ty + 0.65
                regrounded_rocks += 1

        emitted_templates.add(new_tpl.lower())
        kept_non_bldg += 1
        return (
            f"Object.create {new_tpl}\r\n"
            f"Object.absolutePosition {ox:.3f}/{new_y:.3f}/{oz:.3f}\r\n"
            f"Object.rotation {r0}/{r1}/{r2}\r\n"
            f"Object.layer 1\r\n"
        )

    base_so = block_re.sub(_rewrite_block, v2_so)
    print(
        f"   Base cleanup: dropped={dropped_count} modern/fake objects, kept={kept_non_bldg} "
        f"(sandbags={regrounded_sandbags}, poles={regrounded_poles}, rocks={regrounded_rocks})"
    )

    # Historical Zica bunker positions (reserved before OSM building placement)
    bunker_defs = [
        ("fh_eu_bunker1",  320.0, -560.0, 175.0),
        ("bunkerbox",      398.0, -548.0, 165.0),
        ("bunkerbox",      316.0, -162.0, 160.0),
        ("bunkerbox",       78.0,  426.0, 195.0),
        ("fh_eu_bunker1", -158.0,  526.0, 185.0),
        ("bunkerbox",     -218.0,  522.0, 140.0),
    ]
    bunker_positions = [(px, pz) for _, px, pz, _ in bunker_defs]

    # Generate 100% authentic WWII European FH2 buildings from real OSM + 0.5m GURS nDMP
    osm_cache_dir = os.path.join(WORKSPACE, ".osm_cache")
    ndmp_dir = os.path.join(WORKSPACE, "ndmp")
    ww2_buildings, bldg_stats = generate_ww2_osm_buildings(
        hp=hp,
        sample_h=sample_h,
        osm_cache_dir=osm_cache_dir,
        ndmp_dir=ndmp_dir,
        cp_positions=cp_positions,
        spawner_positions=spawner_positions,
        bunker_positions=bunker_positions,
    )
    print(
        f"   OSM WWII buildings: {bldg_stats['placed_total']} placed from {bldg_stats['osm_total']} OSM polygons "
        f"| categories={bldg_stats['by_category']} "
        f"| churches={bldg_stats['churches']} "
        f"| Papirnica Vevce halls={bldg_stats['mill_halls']}, chimneys={bldg_stats['chimneys']}, tanks={bldg_stats['tanks']}"
    )

    bldg_footprints = [(cx, cz, clear_r) for _, _, _, _, _, cx, cz, clear_r in ww2_buildings]

    def hits_building(px: float, pz: float, pad: float = 0.5) -> bool:
        for bx, bz, br in bldg_footprints:
            if (px - bx) ** 2 + (pz - bz) ** 2 < (br + pad) ** 2:
                return True
        return False

    bldg_lines = ["\r\nrem *** Real OSM + GURS nDMP WWII European FH2 Buildings ***"]
    for tpl, px, py, pz, pyaw, _, _, _ in ww2_buildings:
        assert tpl.lower() in templates, f"Missing FH2 server template: {tpl}"
        assert tpl.lower() in client_meshes, f"Missing FH2 client staticmesh: {tpl}"
        emitted_templates.add(tpl.lower())
        bldg_lines.append(f"Object.create {tpl}")
        bldg_lines.append(f"Object.absolutePosition {px:.3f}/{py:.3f}/{pz:.3f}")
        bldg_lines.append(f"Object.rotation {pyaw:.1f}/0.0/0.0")
        bldg_lines.append("Object.layer 1")

    placements = []

    def add_placed(tpl: str, px: float, py: float, pz: float, pyaw: float):
        placements.append((tpl, px, py, pz, pyaw))

    # 1. Concrete bunkers along the historical Zica / Zadvor / Papirnica Vevce line
    for tpl, px, pz, pyaw in bunker_defs:
        py = sample_h(px, pz)
        if py >= SEA_WATER_LEVEL + 0.35:
            add_placed(tpl, px, py, pz, pyaw)

    # Spatial grid of road corridors (used by wire, props & yards so nothing blocks drivable roads)
    from collections import defaultdict
    _rcell = 32.0
    _rgrid: dict = defaultdict(list)
    for _surf, _rpts, _ in (roads or []):
        _hw = 0.5 * SURFACE_SPECS[_surf][1]
        for _i in range(len(_rpts) - 1):
            _x0, _z0 = _rpts[_i]
            _x1, _z1 = _rpts[_i + 1]
            _seg = (_x0, _z0, _x1, _z1, _hw)
            for _gx in range(int(math.floor((min(_x0, _x1) - 10.0) / _rcell)), int(math.floor((max(_x0, _x1) + 10.0) / _rcell)) + 1):
                for _gz in range(int(math.floor((min(_z0, _z1) - 10.0) / _rcell)), int(math.floor((max(_z0, _z1) + 10.0) / _rcell)) + 1):
                    _rgrid[(_gx, _gz)].append(_seg)

    def _road_clear_dist(px: float, pz: float) -> float:
        """Distance (m) from a point to the nearest road/trail/rail EDGE (99 if none within ~10 m)."""
        best = 99.0
        for x0, z0, x1, z1, hw in _rgrid.get((int(math.floor(px / _rcell)), int(math.floor(pz / _rcell))), ()):
            dx, dz = x1 - x0, z1 - z0
            l2 = dx * dx + dz * dz
            t = 0.0 if l2 < 1e-9 else max(0.0, min(1.0, ((px - x0) * dx + (pz - z0) * dz) / l2))
            d = math.hypot(px - (x0 + t * dx), pz - (z0 + t * dz)) - hw
            if d < best:
                best = d
        return best

    def _hits_road_or_cp(px: float, pz: float, pad: float = 2.0) -> bool:
        for cx_p, cz_p in cp_positions:
            if (px - cx_p) ** 2 + (pz - cz_p) ** 2 < (8.0 + pad) ** 2:
                return True
        for sx_p, sz_p in spawner_positions:
            if (px - sx_p) ** 2 + (pz - sz_p) ** 2 < (4.5 + pad) ** 2:
                return True
        return _road_clear_dist(px, pz) < pad

    # 2. Zica barbed-wire belts: contiguous 9 m `barbedfence2` panels laid END-TO-END along each smoothed arc
    #    (panel long axis = local X, so yaw = bearing - 90), a staggered 2nd depth row, deliberate 2-panel
    #    (~18 m, vehicle-wide) assault gaps funnelled by `barbedfence3` wings + mine signs.
    wire_arcs = [
        [(-340.0, 440.0), (-290.0, 465.0), (-245.0, 488.0), (-145.0, 495.0), (-85.0, 470.0)],
        [(180.0, -595.0), (225.0, -590.0), (275.0, -582.0), (315.0, -578.0)],
        [(392.0, -570.0), (445.0, -558.0), (495.0, -542.0), (545.0, -520.0)],
        [(260.0, -180.0), (295.0, -172.0)],
        [(395.0, -155.0), (435.0, -148.0)],
    ]
    WIRE_PITCH = 8.8
    skipped_wires = 0
    wire_panels = 0
    wire_gaps = 0
    wire_xy: list[tuple[float, float]] = []
    for arc in wire_arcs:
        dense = _resample_polyline(arc, step=WIRE_PITCH)
        chords = []
        for k in range(len(dense) - 1):
            (ax, az), (bx, bz) = dense[k], dense[k + 1]
            cl = math.hypot(bx - ax, bz - az)
            if cl < 4.0:
                continue
            chords.append((ax, az, bx, bz, (bx - ax) / cl, (bz - az) / cl))
        arc_len = sum(math.hypot(c[2] - c[0], c[3] - c[1]) for c in chords)
        use_gaps = arc_len >= 90.0
        gap_ks = {k for k in range(len(chords)) if use_gaps and k % 9 in (4, 5)}
        n_rows = 2 if arc_len >= 80.0 else 1
        for row in range(n_rows):
            valid = []
            for k, (ax, az, bx, bz, ux, uz) in enumerate(chords):
                nx_, nz_ = -uz, ux
                if nz_ < -0.3 or (abs(nz_) <= 0.3 and nx_ < 0):
                    nx_, nz_ = -nx_, -nz_
                off = 2.4 * row
                pts_chk = [((ax + bx) * 0.5 + nx_ * off, (az + bz) * 0.5 + nz_ * off),
                           (ax + nx_ * off, az + nz_ * off), (bx + nx_ * off, bz + nz_ * off)]
                ok = k not in gap_ks
                if ok:
                    for qx, qz in pts_chk:
                        if (sample_h(qx, qz) < SEA_WATER_LEVEL + 0.35 or hits_building(qx, qz, pad=1.0)
                                or _road_clear_dist(qx, qz) < 1.5
                                or _hits_road_or_cp(qx, qz, pad=1.0)):
                            ok = False
                            skipped_wires += 1
                            break
                valid.append(ok)
            # Drop isolated single panels (a lone panel between obstacles looks like a stray piece)
            for k in range(len(valid)):
                if valid[k] and not ((k > 0 and valid[k - 1]) or (k + 1 < len(valid) and valid[k + 1])):
                    valid[k] = False
            for k, (ax, az, bx, bz, ux, uz) in enumerate(chords):
                if not valid[k]:
                    continue
                nx_, nz_ = -uz, ux
                if nz_ < -0.3 or (abs(nz_) <= 0.3 and nx_ < 0):
                    nx_, nz_ = -nx_, -nz_
                off = 2.4 * row
                mx, mz = (ax + bx) * 0.5 + nx_ * off, (az + bz) * 0.5 + nz_ * off
                hy = min(sample_h(mx, mz), sample_h(ax + nx_ * off, az + nz_ * off), sample_h(bx + nx_ * off, bz + nz_ * off))
                yaw = math.degrees(math.atan2(ux, uz)) - 90.0
                add_placed("barbedfence2", mx, hy, mz, yaw)
                wire_xy.append((mx, mz))
                wire_panels += 1
                if row == 0:
                    # Mine sign every 4th panel on the enemy (front) side
                    if k % 4 == 1:
                        sx, sz = mx - nx_ * 4.0, mz - nz_ * 4.0
                        if sample_h(sx, sz) >= SEA_WATER_LEVEL + 0.35 and not hits_building(sx, sz, pad=0.5):
                            add_placed("common_minesignal_german", sx, sample_h(sx, sz), sz, yaw + 90.0)
                    # Assault-gap funnel wings + flank mine signs
                    for nb, ex, ez in ((k - 1, ax, az), (k + 1, bx, bz)):
                        if nb in gap_ks:
                            wx_, wz_ = ex + nx_ * 2.9, ez + nz_ * 2.9
                            if sample_h(wx_, wz_) >= SEA_WATER_LEVEL + 0.35 and not hits_building(wx_, wz_, pad=0.8):
                                add_placed("barbedfence3", wx_, sample_h(wx_, wz_), wz_, math.degrees(math.atan2(nx_, nz_)))
                                wire_xy.append((wx_, wz_))
                            fx, fz = ex - nx_ * 2.5, ez - nz_ * 2.5
                            if sample_h(fx, fz) >= SEA_WATER_LEVEL + 0.35 and not hits_building(fx, fz, pad=0.5):
                                add_placed("common_minesignal_german", fx, sample_h(fx, fz), fz, yaw + 90.0)
                            wire_gaps += 1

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
        if py >= SEA_WATER_LEVEL + 0.35 and not hits_building(px, pz, pad=0.5):
            add_placed(tpl, px, py, pz, pyaw)

    fort_lines = ["\r\nrem *** Full-Span Zero-Hole Ljubljanica WWII Bridges ***"]
    bridge_count = 0
    for tpl, bx, by, bz, byaw in generate_ww2_bridge_statics():
        assert tpl.lower() in templates, f"Missing bridge server template: {tpl}"
        assert tpl.lower() in client_meshes, f"Missing bridge client staticmesh: {tpl}"
        emitted_templates.add(tpl.lower())
        fort_lines.append(f"Object.create {tpl}")
        fort_lines.append(f"Object.absolutePosition {bx:.3f}/{by:.3f}/{bz:.3f}")
        fort_lines.append(f"Object.rotation {byaw:.1f}/0.0/0.0")
        fort_lines.append("Object.layer 1")
        bridge_count += 1

    fort_lines.append("\r\nrem *** May 1945 Ljubljana Landmarks, Rail Freight, Checkpoints & Rural Props ***")
    immersion_props: list[tuple[str, float, float, float, float]] = []

    def add_imm(tpl: str, px: float, pz: float, yaw: float, y_off: float = 0.0, allow_road: bool = False):
        if abs(px) > 945.0 or abs(pz) > 945.0:
            return
        ty = sample_h(px, pz)
        if ty < SEA_WATER_LEVEL + 0.45:
            return
        if not allow_road and _hits_road_or_cp(px, pz, pad=1.0):
            return
        immersion_props.append((tpl, px, ty + y_off, pz, yaw))

    # 1. 4 parked WWII German DRG freight wagons directly on the real Papirnica Vevce OSM rail siding
    wagon_tpls = [
        "drg_gw_o_halle1_static",
        "drg_gw_o_halle2_static",
        "drg_gw_x_erfurt1_static",
        "drg_gw_x_erfurt2_static",
    ]
    for i, (wx, wz, wyaw) in enumerate((rail_siding_spots or [])[:4]):
        add_imm(wagon_tpls[i % len(wagon_tpls)], wx, wz, wyaw, y_off=0.03, allow_road=True)

    # 2. Sv. Urh (-852.5, -891.4) historic May 1945 churchyard, walls & defensive overwatch
    urh_x, urh_z = -852.5, -891.4
    add_imm("cemetry_cross", urh_x + 18.0, urh_z - 10.0, 15.0, y_off=0.0)
    for gi, (dx, dz, gyaw) in enumerate([
        (14.0, -14.0, 15.0), (19.0, -14.0, 15.0), (14.0, -18.5, 15.0),
        (19.0, -18.5, 15.0), (23.0, -12.0, 15.0), (23.0, -16.5, 15.0),
    ]):
        add_imm("cemetry_gravestones_1" if gi % 2 == 0 else "cemetry_gravestones_2", urh_x + dx, urh_z + dz, gyaw)
    add_imm("brickwall_12m", urh_x + 26.0, urh_z - 12.0, 15.0)
    add_imm("brickwall_12m", urh_x + 12.0, urh_z - 22.0, 105.0)
    add_imm("brickwall_5m",  urh_x + 24.0, urh_z - 21.5, 105.0)
    add_imm("bunkerbox",     urh_x + 26.0, urh_z + 10.0, 45.0)
    for dx, dz, syaw in [(20.0, 14.0, 35.0), (29.0, 6.0, 60.0), (24.0, 18.0, 20.0)]:
        add_imm("sandbg_6m", urh_x + dx, urh_z + dz, syaw)
    # Contiguous 3-panel barbed-wire line (end-to-end, aligned) across the hill approach
    _wx0, _wz0, _wx1, _wz1 = urh_x + 16.0, urh_z + 27.0, urh_x + 37.0, urh_z + 7.0
    _wl = math.hypot(_wx1 - _wx0, _wz1 - _wz0)
    _wux, _wuz = (_wx1 - _wx0) / _wl, (_wz1 - _wz0) / _wl
    _wyaw = math.degrees(math.atan2(_wux, _wuz)) - 90.0
    for _k in range(3):
        _t = (_k + 0.5) * (_wl / 3.0)
        add_imm("barbedfence2", _wx0 + _wux * _t, _wz0 + _wuz * _t, _wyaw)

    # 3. Kapela sv. Mihaela / Sostro Cemetery (+388.3, -825.8)
    mih_x, mih_z = 388.3, -825.8
    add_imm("cemetry_cross", mih_x + 13.0, mih_z + 2.0, 0.0)
    for gi, (dx, dz, gyaw) in enumerate([
        (10.0, -5.0, 0.0), (15.0, -5.0, 0.0), (10.0, -9.5, 0.0),
        (15.0, -9.5, 0.0), (10.0, 7.0, 0.0), (15.0, 7.0, 0.0),
    ]):
        add_imm("cemetry_gravestones_1" if gi % 2 == 0 else "cemetry_gravestones_2", mih_x + dx, mih_z + dz, gyaw)

    # 4. Real OSM Slovenian Wayside Crosses / Shrines
    for wx, wz, wyaw in [(161.0, -853.9, 20.0), (-642.3, -577.7, 130.0), (390.7, -353.9, 90.0)]:
        add_imm("catholic_cross", wx, wz, wyaw)

    # 5. Bridge Approach Checkpoints (strictly outside driving lanes!)
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        vx, vz = math.cos(rad), -math.sin(rad)
        lat = b.half_w + 3.0
        for sign in (-1.0, 1.0):
            ax = b.cx + sign * (b.deck_half + 7.5) * ux
            az = b.cz + sign * (b.deck_half + 7.5) * uz
            add_imm("fh_crossing_sign", ax + lat * vx, az + lat * vz, b.yaw_deg if sign > 0 else b.yaw_deg + 180.0, y_off=0.0, allow_road=True)
            add_imm("sandbg_6m", ax - lat * vx, az - lat * vz, b.yaw_deg + 90.0, y_off=0.0, allow_road=True)
            add_imm("ammocrate_medium_3pcs", ax - (lat + 1.8) * vx, az - (lat + 1.8) * vz, b.yaw_deg, y_off=0.0, allow_road=True)
            add_imm("barrel_green", ax + (lat + 1.5) * vx, az + (lat + 1.5) * vz, 0.0, y_off=0.50, allow_road=True)

    # 6. Partisan Golovec HQ (-150, -680) & Zadvor Zica Camp (+360, -520)
    for tpl, px, pz, pyaw, yoff in [
        ("alliedtent",           -168.0, -708.0,  20.0, 0.0),
        ("alliedtent_opensides", -130.0, -708.0, -15.0, 0.0),
        ("ammocrate_medium_3pcs",-158.0, -700.0,  15.0, 0.0),
        ("81mm_mortar_crate",    -140.0, -700.0,  40.0, 0.0),
        ("barrel_green",         -174.0, -700.0,   0.0, 0.50),
        ("common_2wheelscart1",  -124.0, -698.0, 110.0, 0.0),
        ("alliedtent_opensides",  382.0, -504.0,  10.0, 0.0),
        ("ammocrate_medium_3pcs", 374.0, -508.0, 175.0, 0.0),
        ("barrel_green",          388.0, -510.0,   0.0, 0.50),
    ]:
        add_imm(tpl, px, pz, pyaw, y_off=yoff)

    # 7. Rural Slovenian village yards: every barn/farmhouse gets a working farmyard; ~40% of village houses get a
    #    rear yard (firewood, hay, carts, barrels, bicycle) plus an optional garden fence. Yards are placed on the
    #    side FARTHEST from roads, never on roads/CPs/spawners/wire/other buildings, and clear their own vegetation.
    farm_props_added = 0
    n_bldg = len(ww2_buildings)
    bxy = np.array([(b[5], b[6], b[7]) for b in ww2_buildings], dtype=np.float64) if n_bldg else np.zeros((0, 3))

    def _hits_other_bldg(px: float, pz: float, pad: float, self_idx: int) -> bool:
        if n_bldg == 0:
            return False
        d2 = (bxy[:, 0] - px) ** 2 + (bxy[:, 1] - pz) ** 2
        d2[self_idx] = 1e12
        return bool(np.any(d2 < (bxy[:, 2] + pad) ** 2))

    # name: (spacing radius m, y_off)
    YARD_PROPS = {
        "firewood": (1.6, 0.0), "barrel_green": (0.8, 0.50), "bicycle": (1.2, 0.0),
        "common_2wheelscart1": (1.8, 0.0), "haystack_small1": (2.4, 0.0), "hayrack": (1.6, 0.0),
        "haystack": (2.2, 0.0), "bulge_haystack": (3.4, 0.0), "common_donkey_cart": (2.4, 0.0),
    }
    HOUSE_YARD = ("firewood", "barrel_green", "bicycle", "common_2wheelscart1", "haystack_small1", "hayrack", "firewood")
    FARM_YARD = ("bulge_haystack", "haystack", "hayrack", "common_donkey_cart", "common_2wheelscart1", "firewood", "haystack_small1")
    for tpl_p in YARD_PROPS:
        assert tpl_p in templates and tpl_p in client_meshes, f"Missing yard prop {tpl_p}"
    assert "france_gardenfence_10m" in templates and "france_gardenfence_10m" in client_meshes

    yard_xy: list[tuple[float, float, float]] = []
    new_footprints: list[tuple[float, float, float]] = []
    fence_added = 0

    def _yard_ok(px: float, pz: float, r: float, self_idx: int) -> bool:
        if abs(px) > 940.0 or abs(pz) > 940.0:
            return False
        if sample_h(px, pz) < SEA_WATER_LEVEL + 0.8:
            return False
        if _hits_other_bldg(px, pz, r + 0.8, self_idx) or _hits_road_or_cp(px, pz, pad=r + 1.2):
            return False
        for wx_, wz_ in wire_xy:
            if (px - wx_) ** 2 + (pz - wz_) ** 2 < (r + 4.0) ** 2:
                return False
        for qx, qz, qr in yard_xy:
            if (px - qx) ** 2 + (pz - qz) ** 2 < (r + qr + 0.6) ** 2:
                return False
        return True

    for idx, (tpl_b, _, _, _, pyaw_b, cx_b, cz_b, clear_r) in enumerate(ww2_buildings):
        if farm_props_added >= 520:
            break
        spec_b = WW2_CATALOG.get(tpl_b.lower())
        if spec_b is None:
            continue
        is_farm = spec_b.category == "barn" or tpl_b == "farmhouse_01_cls"
        if not is_farm and spec_b.category != "house":
            continue
        h = (idx * 2654435761 + 97) & 0xFFFFFFFF
        if not is_farm and (h >> 8) % 100 >= 40:
            continue
        yr = math.radians(pyaw_b)
        ex = (math.cos(yr), -math.sin(yr))
        ez = (math.sin(yr), math.cos(yr))
        hx, hz = 0.5 * spec_b.w_x, 0.5 * spec_b.d_z
        best = None
        for (vx, vz), half in ((ez, hz), ((-ez[0], -ez[1]), hz), (ex, hx), ((-ex[0], -ex[1]), hx)):
            px, pz = cx_b + vx * (half + 4.4), cz_b + vz * (half + 4.4)
            if not _yard_ok(px, pz, 1.0, idx):
                continue
            score = min(_road_clear_dist(px, pz), 40.0)
            if best is None or score > best[0]:
                best = (score, vx, vz, half)
        if best is None:
            continue
        _, vx, vz, half = best
        tx, tz = -vz, vx  # tangent along the yard side
        n_props = 3 if is_farm else (2 if (h >> 4) % 3 == 0 else 1)
        pool = FARM_YARD if is_farm else HOUSE_YARD
        for j in range(n_props):
            tpl_p = pool[((h >> (3 * j + 12)) + j) % len(pool)]
            r_p, y_off = YARD_PROPS[tpl_p]
            lat = (j - 0.5 * (n_props - 1)) * (r_p * 2.0 + 2.2)
            out = half + 4.4 + (1.2 if j % 2 else 0.0) + (r_p * 0.4)
            px = cx_b + vx * out + tx * lat
            pz = cz_b + vz * out + tz * lat
            if not _yard_ok(px, pz, r_p, idx):
                continue
            yaw_p = (h >> (5 * j)) % 360
            immersion_props.append((tpl_p, px, sample_h(px, pz) + y_off, pz, float(yaw_p)))
            yard_xy.append((px, pz, r_p))
            if tpl_p != "barrel_green":
                new_footprints.append((px, pz, max(1.4, r_p)))
            farm_props_added += 1
        # Garden fence along the outer edge of village-house yards (10 m panel, origin is at the panel end)
        if not is_farm and (h >> 16) % 2 == 0:
            fcx = cx_b + vx * (half + 12.5)
            fcz = cz_b + vz * (half + 12.5)
            ends_ok = all(
                not _hits_other_bldg(fcx + tx * s, fcz + tz * s, 1.0, idx)
                and not _hits_road_or_cp(fcx + tx * s, fcz + tz * s, pad=1.5)
                and sample_h(fcx + tx * s, fcz + tz * s) >= SEA_WATER_LEVEL + 0.8
                for s in (-4.8, 0.0, 4.8)
            )
            if ends_ok and _yard_ok(fcx, fcz, 2.0, idx):
                fyaw = math.degrees(math.atan2(-tz, tx))
                fr = math.radians(fyaw)
                ox = fcx + 4.75 * math.cos(fr) - 0.02 * math.sin(fr)
                oz = fcz - 4.75 * math.sin(fr) - 0.02 * math.cos(fr)
                if sample_h(ox, oz) >= SEA_WATER_LEVEL + 0.8:
                    immersion_props.append(("france_gardenfence_10m", ox, sample_h(fcx, fcz), oz, fyaw))
                    yard_xy.append((fcx, fcz, 2.0))
                    fence_added += 1
                    farm_props_added += 1

    # Let vegetation clearing + overgrowth pruning + lightmap contact shadows see the new yard props
    bldg_footprints.extend(new_footprints)

    imm_added = 0
    for tpl, px, py, pz, pyaw in immersion_props:
        assert tpl.lower() in templates, f"Missing immersion server template: {tpl}"
        assert tpl.lower() in client_meshes, f"Missing immersion client staticmesh: {tpl}"
        emitted_templates.add(tpl.lower())
        fort_lines.append(f"Object.create {tpl}")
        fort_lines.append(f"Object.absolutePosition {px:.3f}/{py:.3f}/{pz:.3f}")
        fort_lines.append(f"Object.rotation {pyaw:.1f}/0.0/0.0")
        fort_lines.append("Object.layer 1")
        imm_added += 1

    fort_lines.append("\r\nrem *** May 1945 Ljubljana Zica Fortifications ***")
    added = 0
    for tpl, px, py, pz, pyaw in placements:
        assert tpl.lower() in templates, f"Missing FH2 static fortification template: {tpl}"
        assert tpl.lower() in client_meshes, f"Missing FH2 client staticmesh: {tpl}"
        if abs(px) > 945.0 or abs(pz) > 945.0:
            continue
        emitted_templates.add(tpl.lower())
        fort_lines.append(f"Object.create {tpl}")
        fort_lines.append(f"Object.absolutePosition {px:.3f}/{py:.3f}/{pz:.3f}")
        fort_lines.append(f"Object.rotation {pyaw:.1f}/0.0/0.0")
        fort_lines.append("Object.layer 1")
        added += 1

    # Final strict verification: every single emitted static exists on BOTH server and client
    for et in sorted(emitted_templates):
        assert et in templates, f"Emitted static missing from server archives: {et}"
        assert et in client_meshes, f"Emitted static missing from client .staticmesh archives: {et}"

    print(
        f"   Added {bridge_count} bridge pieces + {imm_added} immersion props (incl. {farm_props_added} village-yard farm props, {fence_added} garden fences) "
        f"+ {added} Zica fortifications ({wire_panels} wire panels, {wire_gaps} assault-gap flanks, skipped {skipped_wires} wire checks near buildings/roads/water); "
        f"verified {len(emitted_templates)} unique static templates on server+client"
    )
    return (
        base_so.rstrip() + "\r\n" + "\r\n".join(bldg_lines) + "\r\n" + "\r\n".join(fort_lines) + "\r\n",
        bldg_footprints,
        bldg_stats,
    )


OVERGROWTH_Y_OFFSETS = {
    "nc_pinebig01": 4.96,
    "nc_pine_cluster01": 9.69,
    "nc_pine_cluster02": 5.38,
    "nc_oak01": 6.84,
    "nc_oak02": 7.90,
    "nc_birch01": 8.31,
    "nc_birch_cluster01": 9.98,
    "nc_medbush01": 0.81,
    "nc_leafybush01": 0.78,
    "nc_slybush01": 0.78,
}

# Replace oversized ~20m multi-tree clusters with 1:1 proportional 10-13m European trees
TREE_SCALE_REMAP = {
    "nc_pine_cluster01": "nc_pinebig01",
    "nc_birch_cluster01": "nc_birch01",
}


def prune_overgrowth_collision(
    og_text: str,
    bldg_footprints: list[tuple[float, float, float]],
    sample_h=None,
) -> tuple[str, int]:
    """Remove OvergrowthCollision trees inside building footprints & seat trunks above ground."""
    from collections import defaultdict

    cell = 48.0
    grid: dict[tuple[int, int], list[tuple[float, float, float]]] = defaultdict(list)
    for bx, bz, br in bldg_footprints:
        r_pad = br + 1.5
        gx0 = int(math.floor((bx - r_pad) / cell))
        gx1 = int(math.floor((bx + r_pad) / cell))
        gz0 = int(math.floor((bz - r_pad) / cell))
        gz1 = int(math.floor((bz + r_pad) / cell))
        for gx in range(gx0, gx1 + 1):
            for gz in range(gz0, gz1 + 1):
                grid[(gx, gz)].append((bx, bz, r_pad))

    pruned = 0
    block_re = re.compile(
        r"(Object\.create\s+(\S+)\s*\r?\n"
        r"Object\.absoluteTransformation\s+(\[[^\]]+\]\[[^\]]+\]\[[^\]]+\])\[([-\d.]+)/([-\d.]+)/([-\d.]+)/1\]\s*\r?\n"
        r"Object\.isOvergrowth\s+\d+\s*\r?\n?)",
    )

    def _filter_tree(m: re.Match) -> str:
        nonlocal pruned
        tpl = m.group(2)
        rot_rows = m.group(3)
        tx, ty, tz = float(m.group(4)), float(m.group(5)), float(m.group(6))
        gx, gz = int(math.floor(tx / cell)), int(math.floor(tz / cell))
        for bx, bz, r_pad in grid.get((gx, gz), ()):
            if (tx - bx) ** 2 + (tz - bz) ** 2 < r_pad * r_pad:
                pruned += 1
                return ""
        if sample_h is not None:
            tpl_norm = TREE_SCALE_REMAP.get(tpl.lower(), tpl.lower())
            tpl = tpl_norm
            y_off = OVERGROWTH_Y_OFFSETS.get(tpl_norm, 0.0)
            ty = sample_h(tx, tz) + y_off
        return (
            f"Object.create {tpl}\r\n"
            f"Object.absoluteTransformation {rot_rows}[{tx:.3f}/{ty:.3f}/{tz:.3f}/1]\r\n"
            f"Object.isOvergrowth 1\r\n"
        )

    cleaned = block_re.sub(_filter_tree, og_text)
    return cleaned, pruned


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


def write_utxt_localization(level_id: str, display_name: str, briefing: str, cps: list, kit_labels: list[tuple[str, str]]):
    """Write dedicated UTF-16LE BOM localization file into FH2 localization/english/."""
    loc_dir = os.path.join(FH2_MOD, "localization", "english")
    os.makedirs(loc_dir, exist_ok=True)
    utxt_path = os.path.join(loc_dir, f"{level_id}.utxt")
    entries = [
        (f"HUD_LEVELNAME_{level_id}", display_name),
        (f"LOADINGSCREEN_MAPDESCRIPTION_{level_id}", briefing),
        ("HUD_TEAMNAME_YU", "YUGOSLAV PARTISANS"),
        ("ARMY_YU", "Yugoslav Partisans (NOVJ)"),
        ("EOR_winningteam_YU", "YUGOSLAV PARTISANS WON THE BATTLE"),
    ]
    for yu_kit, label in kit_labels:
        entries.append((f"HUD_TEXT_MENU_SPAWN_KIT_{yu_kit.upper()}", label))
    for _, cp_key, label, _, _, _ in cps:
        entries.append((cp_key, label))
    content = "\r\n".join(f"{k}\x1b\x1b{v}\x1b\x1b" for k, v in entries) + "\r\n"
    with open(utxt_path, "wb") as f:
        f.write(b"\xff\xfe" + content.encode("utf-16-le"))
    print(f"   Wrote UTF-16LE localization: {utxt_path} ({len(entries)} entries)")


def build_variant(variant: dict, templates: set[str], client_meshes: set[str], incs: set[str], v2_data: dict):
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

    # Warm-weather May 1945 Yugoslav Partisan kits + olive-drab soldiers (custom_client.zip recolors ru_late_c & ru_1p_c)
    team1_kits = [
        (0, "YU_Scout",                          "re_light_soldier", "Kits/YU/YU_Scout.inc",                          "IZVIDNIK (Scout)"),
        (1, "YU_SMGAssault",                     "re_heavy_soldier", "Kits/YU/YU_SMGAssault.inc",                     "BRZOSTRELEC (SMG)"),
        (2, "YU_RifleAssault",                   "re_light_soldier", "Kits/YU/YU_RifleAssault.inc",                   "STRELEC (Rifleman)"),
        (3, "YU_LMG_Limited",                    "re_heavy_soldier", "Kits/YU/YU_LMG_Limited.inc",                    "PUSKOMITRALJEZEC (LMG - Limited)"),
        (4, "YU_Engineer_satchel",               "re_light_soldier", "Kits/YU/YU_Engineer_satchel.inc",               "MINER / PIONIR (Engineer)"),
        (5, "YU_AntitankAssault_faustnik_Limited","re_heavy_soldier", "Kits/YU/YU_AntitankAssault_faustnik_Limited.inc","PROTIOTANKOVSKI (AT - Limited)"),
        (6, "YU_NCO",                            "re_nco_soldier",   "Kits/YU/YU_NCO.inc",                            "VODNIK / KOMANDIR (NCO)"),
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
    for _, _, soldier, _, _ in team1_kits:
        assert soldier.lower() in templates, f"Missing soldier: {soldier}"
    for _, kit, soldier, inc in team2_kits:
        assert kit.lower() in templates, f"Missing kit: {kit}"
        assert soldier.lower() in templates, f"Missing soldier: {soldier}"
        assert inc.lower() in incs, f"Missing .inc: {inc}"
    yu_kit_files = build_yu_kit_includes(team1_kits)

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
    # True real-world May 1945 Ljubljana locations inside our 2km x 2km map window
    cps = [
        (1, f"CP_64_{level_id}_partisan_hq",     "Golovec - Dobrunje Ridge (Stab NOVJ)",          -150.0, -680.0, 1),
        (2, f"CP_64_{level_id}_zadvor",          "Zadvor Zica Bunker Line (Bunkerji Zadvor)",      360.0, -520.0, 2 if is_breakthrough else 0),
        (3, f"CP_64_{level_id}_zadvor_bridge",   "Zadvor South Crossing (Most Zadvor)",            340.0, -140.0, 2 if is_breakthrough else 0),
        (4, f"CP_64_{level_id}_vevce_east",      "Vevce East Strongpoint (Vzhodno Vevce)",         110.0,  440.0, 2 if is_breakthrough else 0),
        (5, f"CP_64_{level_id}_papirnica_vevce", "Papirnica Vevce (Paper Mill & Axis Command)",   -190.0,  545.0, 2 if is_breakthrough else 0),
        (6, f"CP_64_{level_id}_vevce_north",     "Vevce North Bank (Papirniski trg)",             -120.0,  810.0, 2),
    ]
    for cp_id, cp_key, label, wx, wz, team in cps:
        th = sample_h(wx, wz)
        assert th >= SEA_WATER_LEVEL + 0.5, f"CP {cp_key} underwater: {th:.2f}m"

    sky_dds = build_ljubljana_skydome_dds(os.path.join(WORKSPACE, ".dem_cache"), is_predawn=is_predawn)
    custom_cli, custom_menu = build_custom_flag_archives(out_dir, sky_dds)

    # ClientArchives.con & tmp.con
    client_archives_con = (
        f"fileManager.mountArchive levels/{level_id}/custom_client.zip Objects\r\n"
        f"fileManager.mountArchive levels/{level_id}/custom_menu_client.zip Menu\r\n"
    ).encode("latin1")

    tmp_lines = ["rem $fh2_donotread", "rem *** KIT LOADERS ***"]
    for _, _, _, yu_inc, _ in team1_kits:
        tmp_lines.append(f"run {yu_inc}")
    tmp_lines.append("run Kits/YU/YU_NCO_rifle.inc")
    all_incs = sorted(set([x[3] for x in team2_kits] + [x[1] for x in pickup_kits]))
    for inc in all_incs:
        tmp_lines.append(f"run ../../objects/{inc}")
    tmp_lines += [
        "",
        "rem *** KITSETS ***",
        "run ../../objects/kits/re/re_kits.inc",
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

    # Sky.con (pre-dawn mist vs crisp May daylight, both with 360-degree Ljubljana mountain horizon)
    if is_predawn:
        sky_con = build_predawn_sky_con(level_id)
        view_dist = 460
    else:
        sky_txt = v2_data["sky"].decode("latin1").replace("slovenia_golovec_v2", level_id)
        sky_txt = re.sub(r"Skydome\.skyTexture\s+\S+", r"Skydome.skyTexture objects\\textures\\sky\\slovenia_sky", sky_txt, flags=re.I)
        sky_txt = re.sub(r"Skydome\.domeRotation\s+\S+", "Skydome.domeRotation 0", sky_txt, flags=re.I)
        sky_con = sky_txt.encode("latin1")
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
        'gameLogic.setTeamName 1 "YU"',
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
    for slot, k1, s1, _, _ in team1_kits:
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

    # GameplayObjects.con — infantry-first May 1945 Ljubljana force mix (exact stock FH2 structure)
    spawner_defs = []
    spawner_creates = []
    spawner_positions = []

    def add_spawner(sp_name: str, cp_id: int, v1: str, v2: str, x: float, z: float, yaw: float = 0.0, water: bool = False):
        assert v1.lower() in templates, f"Missing team1 template: {v1}"
        assert v2.lower() in templates, f"Missing team2 template: {v2}"
        y = SEA_WATER_LEVEL + 0.35 if water else sample_h(x, z) + 0.35
        if not water:
            assert y >= SEA_WATER_LEVEL + 0.65, f"Spawner {sp_name} too close to water: {y:.2f}m"
            spawner_positions.append((x, z))
        spawner_defs.extend([
            f"ObjectTemplate.create ObjectSpawner {sp_name}",
            f"ObjectTemplate.activeSafe ObjectSpawner {sp_name}",
            "ObjectTemplate.isNotSaveable 1",
            "ObjectTemplate.hasMobilePhysics 0",
            f"ObjectTemplate.setObjectTemplate 1 {v1}",
            f"ObjectTemplate.setObjectTemplate 2 {v2}",
            "ObjectTemplate.minSpawnDelay 20",
            "ObjectTemplate.maxSpawnDelay 40",
            "",
        ])
        spawner_creates.extend([
            f"   Object.create {sp_name}",
            f"   Object.absolutePosition {x:.3f}/{y:.3f}/{z:.3f}",
            f"   Object.rotation {yaw:.1f}/0.0/0.0",
            f"   Object.setControlPointId {cp_id}",
            "   Object.layer 1",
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

    # CP 4 — Vevce East Strongpoint: MG42 overwatch, scout car, AA
    add_spawner("WW2_Vevce_MG",         4, "maxim_mg_sandbag",       "mg42_lafette",      86.0,  428.0, 195.0)
    add_spawner("WW2_Vevce_Scout",      4, "ba_64m",                 "bmw_r75",          102.0,  428.0,   0.0)
    add_spawner("WW2_Vevce_AA",         4, "zis3_static",            "flakvierling38",   122.0,  450.0, 180.0)

    # CP 5 — Papirnica Vevce (Paper Mill & Axis Command): Mortar battery, MG42, PaK 40, Kubelwagen
    add_spawner("WW2_Mill_Mortar",      5, "3inchmortar",            "81mm_mortar_m1",  -164.0,  536.0, 185.0)
    add_spawner("WW2_Mill_MG",          5, "maxim_mg_sandbag",       "mg42_lafette",    -208.0,  526.0, 150.0)
    add_spawner("WW2_Mill_AT",          5, "zis3_static",            "pak40_static",    -198.0,  559.0, 180.0)
    add_spawner("WW2_Mill_Jeep",        5, "willysmb_us",            "kubelwagen",      -176.0,  540.0, 180.0)

    # CP 6 — Vevce North Bank (Papirniski trg): 1 light Hetzer, Sd.Kfz. 251, OpelBlitz Flak, Flakvierling 38
    add_spawner("WW2_Axis_Hetzer",      6, "m3a1_stuart",            "hetzer_1945",     -104.0,  798.0, 180.0)
    add_spawner("WW2_Axis_APC",         6, "universalcarrier_bren",  "sdkfz251_d",      -134.0,  798.0, 180.0)
    add_spawner("WW2_Axis_Truck",       6, "studebaker_us6",         "opelblitz_flak38", -96.0,  824.0, 180.0)
    add_spawner("WW2_Axis_AA",          6, "zis3_static",            "flakvierling38",  -142.0,  824.0, 180.0)

    # Ljubljanica River flanking boats (water level)
    add_spawner("WW2_Boat_Mill",        5, "sturmboot39", "sturmboot39", -240.0, 586.0, 90.0, water=True)
    add_spawner("WW2_Boat_Zadvor",      3, "sturmboot39", "sturmboot39",  370.0, -76.0, 12.0, water=True)

    # WWII Weapon Pickup Crates at bunkers & key strongpoints
    add_spawner("WW2_Pickup_HQ_SMG",       1, "BW_PickUpAssaultStenMK2", "GW_PickUpAssaultG43",     -146.0, -674.0, 0.0)
    add_spawner("WW2_Pickup_HQ_MG",        1, "BW_PickUpSupportBrenMK2", "GE_PickUpMG42Lafette",    -156.0, -674.0, 0.0)
    add_spawner("WW2_Pickup_Zadvor_MG",    2, "BW_PickUpSupportBrenMK2", "GE_PickUpMG42Lafette",     354.0, -526.0, 0.0)
    add_spawner("WW2_Pickup_Zadvor_AT",    2, "BW_PickUpAntitankPiat",   "GW_PickUpPanzerfaust60m",  364.0, -526.0, 0.0)
    add_spawner("WW2_Pickup_Bridge_CQB",   3, "RE_PickUpAssaultPPSh41",  "GW_PickUpPanzerfaust60m",  334.0, -138.0, 0.0)
    add_spawner("WW2_Pickup_Vevce_Sniper", 4, "RE_PickUpSniper",         "GW_PickUpSniperK98Late",   106.0,  444.0, 0.0)
    add_spawner("WW2_Pickup_Vevce_CQB",    4, "BW_PickUpAssaultStenMK2", "GW_PickUpAssaultStG44",    114.0,  436.0, 0.0)
    add_spawner("WW2_Pickup_Mill_CQB",     5, "RE_PickUpAssaultPPSh41",  "GW_PickUpAssaultStG44",   -184.0,  549.0, 0.0)
    add_spawner("WW2_Pickup_Mill_Sniper",  5, "RE_PickUpSniper",         "GW_PickUpSniperK98Late",  -194.0,  541.0, 0.0)
    add_spawner("WW2_Pickup_AxisHQ_AT",    6, "BW_PickUpAntitankPiat",   "GW_PickUpPanzerfaust60m", -116.0,  806.0, 0.0)

    gpo = [
        f"rem *** {variant['display_name']} ***",
        "rem Auto-added FH2 AiFixes",
        "run /AIFixes/aifixes.con",
        "",
        "rem ********** Object Spawner **********",
        *spawner_defs,
        "if v_arg1 == host",
        "",
        *spawner_creates,
        "endIf",
        "",
        "rem ********** Spawn Points **********",
    ]

    # 6 dry infantry spawn points per CP (36 total) — outside host guard
    spawn_positions = []
    for cp_id, cp_key, label, wx, wz, team in cps:
        for s_idx in range(6):
            ang = math.radians(s_idx * 60.0)
            sx = wx + 8.0 * math.cos(ang)
            sz = wz + 8.0 * math.sin(ang)
            sy = sample_h(sx, sz) + 0.15
            if sy < SEA_WATER_LEVEL + 0.4:
                sx, sz, sy = wx, wz, sample_h(wx, wz) + 0.15
            spawn_positions.append((sx, sz))
            sp_id = f"{cp_key}_spawn_{s_idx + 1}"
            gpo.extend([
                f"ObjectTemplate.create SpawnPoint {sp_id}",
                f"ObjectTemplate.activeSafe SpawnPoint {sp_id}",
                "ObjectTemplate.isNotSaveable 1",
                "ObjectTemplate.setSpawnPositionOffset 0/1.25/0",
                f"ObjectTemplate.setControlPointId {cp_id}",
                "",
                f"Object.create {sp_id}",
                f"Object.absolutePosition {sx:.3f}/{sy:.3f}/{sz:.3f}",
                "Object.rotation 0.0/0.0/0.0",
                "Object.layer 1",
                "",
            ])

    # Build StaticObjects.con AFTER knowing all CP, spawner & spawn point positions
    cp_positions = [(wx, wz) for _, _, _, wx, wz, _ in cps]
    ww2_so, bldg_footprints, bldg_stats = build_ww2_static_objects(
        v2_data["so"],
        hp,
        sample_h,
        templates,
        client_meshes,
        cp_positions=cp_positions,
        spawner_positions=spawner_positions + spawn_positions,
        roads=v2_data["roads"],
        rail_siding_spots=v2_data["rail_siding_spots"],
    )

    # Clean visual Overgrowth.raw & Undergrowth.raw + re-bake WWII Lightmaps (cached across both variants!)
    if "veg_lm_cache" not in v2_data:
        with zipfile.ZipFile(V2_SRV, "r") as z_vs:
            v2_og_raw = np.frombuffer(z_vs.read("Overgrowth/Overgrowth.raw"), dtype=np.uint8).reshape(1025, 1025)
        with zipfile.ZipFile(V2_CLI, "r") as z_vc:
            v2_ug_raw = np.frombuffer(z_vc.read("Undergrowth.raw"), dtype=np.uint8).reshape(1025, 1025)
        og_clean_raw, ug_clean_raw, veg_stats = clean_visual_vegetation(
            v2_og_raw, v2_ug_raw, hp, v2_data["roads"], bldg_footprints, cp_positions
        )
        print(f"   Cleaned visual vegetation: cleared {veg_stats['og_cleared_px']} Overgrowth px & {veg_stats['ug_cleared_px']} Undergrowth px")
        lm_pack = rebake_ww2_lightmaps(
            hp, v2_data["nx"], v2_data["ny"], v2_data["nz"], bldg_footprints, v2_data["cm_south_up"]
        )
        print(f"   Re-baked {len(lm_pack['lightmaps'])} Lightmaps + SimpleShadowmap + groundhemi from real WWII buildings & bridges")
        v2_data["veg_lm_cache"] = {
            "og_raw": og_clean_raw.tobytes(),
            "ug_raw": ug_clean_raw.tobytes(),
            "lm_pack": lm_pack,
        }
    vlc = v2_data["veg_lm_cache"]
    ambient_con = build_ww2_ambient_objects(sample_h)

    # Control Point templates outside host guard (exact stock FH2 flagpole syntax)
    gpo.append("rem ********** Control Points **********")
    cp_creates = []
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
            "rem -------------------------------------",
            "ObjectTemplate.addTemplate flagpole",
            "rem -------------------------------------",
            f"ObjectTemplate.setControlPointName {cp_key}",
            f"ObjectTemplate.team {team}",
            f"ObjectTemplate.controlPointId {cp_id}",
            f"ObjectTemplate.areaValueTeam1 {34 if team == 1 else 25}",
            f"ObjectTemplate.areaValueTeam2 {34 if team == 2 else 25}",
            "ObjectTemplate.timeToGetControl 15",
            "ObjectTemplate.timeToLoseControl 15",
            "ObjectTemplate.unableToChangeTeam 0",
            "ObjectTemplate.onlyTakeableByTeam 0",
            "ObjectTemplate.hoistMinMax 0.2/0.9",
            "",
        ])
        cp_creates.extend([
            f"   Object.create {cp_key}",
            f"   Object.absolutePosition {wx:.3f}/{wy:.3f}/{wz:.3f}",
            "   Object.layer 1",
            "",
        ])

    gpo.extend([
        "if v_arg1 == host",
        "",
        *cp_creates,
        "endIf",
        "",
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
    ])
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
        sa_lines.append(f"aiStrategicArea.createFromControlPoint {cp_key} {cp_id} 50")
        sa_lines.append("aiStrategicArea.layer 1")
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
        "overgrowth/overgrowthcollision.con", "overgrowth/overgrowth.raw", "overgrowth/overgrowth.con",
        "heightmapprimary.raw", "heightmapprimary.mat", "compiledroads.con",
        "ambientobjects.con", "simpleshadowmap.raw", "simpleshadowmapio.raw",
    }
    compiled_roads_con = v2_data["compiled_roads_con"].replace("__LEVEL_ID__", level_id).encode("latin1")
    pruned_trees = 0
    with zipfile.ZipFile(V2_SRV, "r") as zin, zipfile.ZipFile(out_srv, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        seen = set()
        for item in zin.infolist():
            low = item.filename.lower().replace("\\", "/")
            if low in skip_exact or low.startswith("gamemodes/") or low in seen:
                continue
            seen.add(low)
            raw = zin.read(item.filename)
            if low.endswith((".con", ".ai", ".cfg", ".tai", ".emi")):
                raw = raw.decode("latin1").replace("slovenia_golovec_v2", level_id).encode("latin1")
            zout.writestr(item, raw)
        with zipfile.ZipFile(V2_SRV, "r") as z_og:
            og_key = next((n for n in z_og.namelist() if n.lower().replace("\\", "/") == "overgrowth/overgrowthcollision.con"), None)
            if og_key:
                og_raw = z_og.read(og_key).decode("latin1").replace("slovenia_golovec_v2", level_id)
                og_clean, pruned_trees = prune_overgrowth_collision(og_raw, bldg_footprints, sample_h=sample_h)
                og_clean, pruned_road_trees = prune_trees_on_roads(og_clean, v2_data["roads"])
                zout.writestr("Overgrowth/OvergrowthCollision.con", og_clean.encode("latin1"))
            og_con_key = next((n for n in z_og.namelist() if n.lower().replace("\\", "/") == "overgrowth/overgrowth.con"), None)
            if og_con_key:
                og_con_txt = z_og.read(og_con_key).decode("latin1").replace("slovenia_golovec_v2", level_id)
                og_con_txt = og_con_txt.replace("nc_pine_cluster01", "nc_pinebig01").replace("nc_birch_cluster01", "nc_birch01")
                zout.writestr("Overgrowth/Overgrowth.con", og_con_txt.encode("latin1"))
        print(
            f"   Pruned {pruned_trees} OvergrowthCollision trees at buildings "
            f"+ {pruned_road_trees} trees on roads/forest trails"
        )
        zout.writestr("Overgrowth/Overgrowth.raw", vlc["og_raw"])
        zout.writestr("AmbientObjects.con", ambient_con)
        zout.writestr("SimpleShadowmap.raw", vlc["lm_pack"]["simple_shadowmap"])
        zout.writestr("SimpleShadowmapio.raw", vlc["lm_pack"]["simple_shadowmapio"])
        zout.writestr("HeightmapPrimary.raw", v2_data["hp_u16"].tobytes())
        zout.writestr("HeightmapPrimary.mat", v2_data["mat_u8"].tobytes())
        zout.writestr("CompiledRoads.con", compiled_roads_con)
        for k_inc, k_bytes in yu_kit_files.items():
            zout.writestr(k_inc, k_bytes)
        zout.writestr("Init.con", init_con)
        zout.writestr("tmp.con", tmp_con)
        zout.writestr("ClientArchives.con", client_archives_con)
        zout.writestr("StaticObjects.con", ww2_so.encode("latin1"))
        zout.writestr("Sky.con", sky_con)
        zout.writestr("Terrain.con", ww2_terrain)
        zout.writestr("ai/AI.ai", ai_ai)
        for mode in ("gpm_cq", "gpm_coop", "sp1"):
            for sz in ("16", "32", "64"):
                zout.writestr(f"GameModes/{mode}/{sz}/GamePlayObjects.con", gpo_bytes)
                if mode in ("gpm_coop", "sp1"):
                    zout.writestr(f"GameModes/{mode}/{sz}/AI/StrategicAreas.ai", sa_bytes)
        for mode, sz in (("sp2", "32"), ("sp3", "64")):
            zout.writestr(f"GameModes/{mode}/{sz}/GamePlayObjects.con", gpo_bytes)
            zout.writestr(f"GameModes/{mode}/{sz}/AI/StrategicAreas.ai", sa_bytes)

    # Repack client.zip using a strict stock-FH2 client-only allowlist so client.zip
    # NEVER shadows server.zip scripts (tmp.con, GameModes/*, Init.con, StaticObjects.con, etc.).
    out_cli = os.path.join(out_dir, "client.zip")
    cli_allow_prefixes = (
        "colormaps/",
        "detailmaps/",
        "lowdetailmaps/",
        "lightmaps/",
        "envmaps/",
        "hud/minimap/",
        "roads/",
    )
    cli_allow_exact = {
        "overgrowth/overgrowthatlas.tai",
        "overgrowth/overgrowthatlas0.dds",
        "undergrowth.cfg",
        "undergrowth.dat",
        "undergrowth.raw",
        "undergrowthatlas.tai",
        "undergrowthatlas0.dds",
        "water/envmap.dds",
        "groundhemi.dds",
        "lowdetailtexture.dds",
        "terraindata.raw",
    }
    # Replace terraindata.raw, Colormaps, Detailmaps, groundhemi, ingameMap & add real engine Roads/*_compiled.mesh
    override_cli = {}
    override_cli["terraindata.raw"] = v2_data["terraindata_raw"].replace(
        b"Levels/slovenia_golovec_v2/", f"Levels/{level_id}/".encode("latin1")
    )
    assert override_cli["terraindata.raw"].count(f"Levels/{level_id}/".encode("latin1")) == 4
    override_cli["groundhemi.dds"] = vlc["lm_pack"]["groundhemi_dds"]
    override_cli["undergrowth.raw"] = vlc["ug_raw"]
    override_cli["hud/minimap/ingamemap.dds"] = v2_data["ingamemap_dds"]
    for k, bdata in v2_data["colormaps"].items():
        override_cli[k.lower()] = (k, bdata)
    for k, bdata in v2_data["detailmaps"].items():
        override_cli[k.lower()] = (k, bdata)
    for k, bdata in vlc["lm_pack"]["lightmaps"].items():
        override_cli[k.lower()] = (k, bdata)

    with zipfile.ZipFile(V2_CLI, "r") as zin, zipfile.ZipFile(out_cli, "w", compression=zipfile.ZIP_STORED) as zout:
        seen_c = set()
        for item in zin.infolist():
            low = item.filename.lower().replace("\\", "/")
            if low in seen_c or low.startswith("roads/"):
                continue
            if not (low in cli_allow_exact or low.startswith(cli_allow_prefixes)):
                continue
            seen_c.add(low)
            if low in override_cli:
                val = override_cli[low]
                if isinstance(val, tuple):
                    zout.writestr(val[0], val[1])
                else:
                    zout.writestr(item.filename, val)
                continue
            raw = zin.read(item.filename)
            if low.endswith((".con", ".cfg", ".tai", ".emi")):
                raw = raw.decode("latin1").replace("slovenia_golovec_v2", level_id).encode("latin1")
            zout.writestr(item, raw)
        # Write any override keys not present in V2_CLI (e.g. fresh Roads/*_compiled.mesh)
        for rel_road, mesh_bytes in v2_data["road_meshes"].items():
            zout.writestr(rel_road, mesh_bytes)
        if "undergrowth.cfg" not in seen_c:
            with zipfile.ZipFile(V2_SRV, "r") as zsrv:
                ug_key = next((n for n in zsrv.namelist() if n.lower() == "undergrowth.cfg"), None)
                if ug_key:
                    ug_raw = zsrv.read(ug_key).decode("latin1").replace("slovenia_golovec_v2", level_id).encode("latin1")
                    zout.writestr("Undergrowth.cfg", ug_raw)

    # Info/*.desc, loadmap.png, menumaps, and UTF-16LE localization
    mode_label = "Breakthrough" if is_breakthrough else "Conquest"
    desc_xml = f"""<map>
	<name> {xml_escape(variant['display_name'])} </name>
	<briefing locid="LOADINGSCREEN_MAPDESCRIPTION_{level_id}">{xml_escape(variant['briefing'])}</briefing>
	<music> common/sound/menu/music/a_snipers_war.ogg </music>
	<modes>
		<mode type="gpm_cq">
			<maptype ai="1" players="16" type="headon" locid="GAMEMODE_DESCRIPTION_headon">{mode_label} - Golovec and Ljubljanica</maptype>
			<maptype ai="1" players="32" type="headon" locid="GAMEMODE_DESCRIPTION_headon">{mode_label} - Golovec and Ljubljanica</maptype>
			<maptype ai="1" players="64" type="headon" locid="GAMEMODE_DESCRIPTION_headon">{mode_label} - Golovec and Ljubljanica</maptype>
		</mode>
		<mode type="gpm_coop">
			<maptype ai="1" players="16" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Co-Op {mode_label} Partisans vs Axis</maptype>
			<maptype ai="1" players="32" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Co-Op {mode_label} Partisans vs Axis</maptype>
			<maptype ai="1" players="64" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Co-Op {mode_label} Partisans vs Axis</maptype>
		</mode>
		<mode type="sp1"></mode>
		<mode type="sp2"></mode>
		<mode type="sp3"></mode>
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

    write_utxt_localization(
        level_id,
        variant["display_name"],
        variant["briefing"],
        cps,
        [(k, lbl) for _, k, _, _, lbl in team1_kits] + [("YU_NCO_rifle", "VODNIK / STRELEC (NCO Rifle)")],
    )

    # Generate FH2 mapdata.py (sequential Push chain for Breakthrough, balanced Conquest for Daylight)
    mapdata_path = os.path.join(out_dir, "mapdata.py")
    cp_hq = f"CP_64_{level_id}_partisan_hq"
    cp_zad = f"CP_64_{level_id}_zadvor"
    cp_br = f"CP_64_{level_id}_zadvor_bridge"
    cp_vev = f"CP_64_{level_id}_vevce_east"
    cp_mill = f"CP_64_{level_id}_papirnica_vevce"
    cp_north = f"CP_64_{level_id}_vevce_north"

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
    plugin(limitKit, team=1, slot=3, kit="YU_LMG_Limited", limit=0.15),
    plugin(limitKit, team=1, slot=5, kit="YU_AntitankAssault_faustnik_Limited", limit=0.20),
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
        target="{cp_vev}, {cp_mill}",
        attacker=1,
    ),
    plugin(
        push,
        source="{cp_vev}, {cp_mill}",
        target="{cp_north}",
        attacker=1,
    ),
]

spawns = [plugin(teamSPs)]
disable_AI = [plugin(disableSPs)]

rifleNCO = [
    plugin(
        NCOrifleData,
        kits=("YU_NCO", "GW_NCO"),
        soldiers=("re_nco_soldier", "gcwhcamo_nco"),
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
    plugin(limitKit, team=1, slot=3, kit="YU_LMG_Limited", limit=0.15),
    plugin(limitKit, team=1, slot=5, kit="YU_AntitankAssault_faustnik_Limited", limit=0.20),
    plugin(limitKit, team=2, slot=1, kit="GW_SMGAssault_Limited", limit=0.15),
    plugin(limitKit, team=2, slot=3, kit="GW_LMG_MG42_Limited", limit=0.12),
    plugin(limitKit, team=2, slot=5, kit="GW_AntitankAssault60m_Limited", limit=0.20),
]

tickets_cq = [plugin(ticketLoss, ticketLoss1=20, ticketLoss2=20)]

rifleNCO = [
    plugin(
        NCOrifleData,
        kits=("YU_NCO", "GW_NCO"),
        soldiers=("re_nco_soldier", "gcwhcamo_nco"),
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

    meta_toml_path = os.path.join(out_dir, "meta.toml")
    with open(meta_toml_path, "w") as f:
        f.write(
            'layers = [16, 32, 64]\n'
            'intervals = [[0, 25], [26, 54], [55, 100]]\n'
            'front = ["east_late"]\n'
            f'date = "{"1945-05-09" if is_predawn else "1945-05-08"}"\n'
            'teams = ["Yugoslav Partisans", "Germany"]\n'
            'version_added = "2.6"\n'
            'authors = ["Subsubl"]\n'
        )

    # Deploy into FH2 levels folder
    os.makedirs(os.path.join(deploy_dir, "info"), exist_ok=True)
    shutil.copy2(out_srv, os.path.join(deploy_dir, "server.zip"))
    shutil.copy2(out_cli, os.path.join(deploy_dir, "client.zip"))
    shutil.copy2(custom_cli, os.path.join(deploy_dir, "custom_client.zip"))
    shutil.copy2(custom_menu, os.path.join(deploy_dir, "custom_menu_client.zip"))
    shutil.copy2(mapdata_path, os.path.join(deploy_dir, "mapdata.py"))
    shutil.copy2(meta_toml_path, os.path.join(deploy_dir, "meta.toml"))
    for fn in os.listdir(info_dir):
        shutil.copy2(os.path.join(info_dir, fn), os.path.join(deploy_dir, "info", fn))
    print(f"   Deployed -> {deploy_dir}")


def main():
    print("Indexing FH2 + BF2 mounted server templates & client staticmeshes...")
    templates, incs = find_mounted_template_names()
    client_meshes = find_client_staticmeshes()
    print(f"Indexed {len(templates)} templates, {len(client_meshes)} client staticmeshes, and {len(incs)} .inc files")

    with zipfile.ZipFile(V2_SRV, "r") as z:
        hp_raw = np.frombuffer(z.read("HeightmapPrimary.raw"), dtype=np.uint16).reshape(1025, 1025) * 0.01
        v2_so = z.read("StaticObjects.con").decode("latin1")
        v2_sky = z.read("Sky.con")
        v2_terrain = z.read("Terrain.con").decode("latin1")

    print("Building 1945 Ljubljana road network, forest trails, rail spur & zero-hole bridge causeways...")
    osm_cache_dir = os.path.join(WORKSPACE, ".osm_cache")
    roads, road_net_stats = extract_ww2_road_network(osm_cache_dir, hp_raw, max_splines=450)
    print(f"   Extracted {road_net_stats['spline_count']} splines ({road_net_stats['total_km']} km): {road_net_stats['km_by_surface']}")
    hp_graded = grade_bridge_approaches_and_roads(hp_raw, roads)
    rail_siding_spots = extract_rail_siding_spots(roads, hp_graded, count=4, min_spacing=14.0)
    print(f"   Found {len(rail_siding_spots)} Papirnica Vevce rail siding spots for DRG freight wagons")

    print("Synthesizing WWII terraindata.raw, clean 1945 Colormaps & Detailmaps (zero painted asphalt/lines)...")
    t_assets = build_ww2_terrain_assets(WORKSPACE, V2_CLI, V2_SRV, hp_graded, roads)

    # Verify zero holes at all 3 bridge approaches on quantized heightmap
    sh_chk = make_height_sampler(t_assets["hp_m"])
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        lips = [sh_chk(b.cx + s * (b.deck_half + d) * ux, b.cz + s * (b.deck_half + d) * uz) for s in (-1.0, 1.0) for d in (0.0, 1.5, 3.0, 4.0)]
        max_lip_err = max(abs(y - b.y_road) for y in lips)
        print(f"   Bridge {b.name:28s}: y_road={b.y_road:.2f}m, lip_min={min(lips):.2f}m, lip_max={max(lips):.2f}m, max_err={max_lip_err:.3f}m")
        assert max_lip_err <= 0.30, f"Bridge {b.name} approach hole/step: max_err={max_lip_err:.3f}m"

    print("Compiling binary Refractor 2 Roads/*_compiled.mesh...")
    compiled_roads_con, road_meshes, mesh_stats = build_ww2_compiled_roads(roads, t_assets["hp_m"])
    print(f"   Compiled {mesh_stats['meshes']} road meshes ({mesh_stats['total_verts']} verts, {mesh_stats['total_tris']} tris, {mesh_stats['total_mb']} MB)")

    # Verify every road template used in CompiledRoads.con exists in FH2 objects_server.zip
    with zipfile.ZipFile(os.path.join(FH2_MOD, "objects_server.zip"), "r") as zos:
        road_cons = {os.path.basename(n).lower() for n in zos.namelist() if n.lower().startswith("roads/") and n.lower().endswith("_compiled.con")}
    for rtpl in set(re.findall(r"^object\.create\s+(\S+)", compiled_roads_con, re.M)):
        assert f"{rtpl.lower()}_compiled.con" in road_cons, f"Missing FH2 road template: {rtpl}_compiled.con"

    v2_data = {
        "hp": t_assets["hp_m"],
        "hp_u16": t_assets["hp_u16"],
        "nx": t_assets["nx"],
        "ny": t_assets["ny"],
        "nz": t_assets["nz"],
        "mat_u8": t_assets["mat_u8"],
        "terraindata_raw": t_assets["terraindata_raw"],
        "colormaps": t_assets["colormaps"],
        "detailmaps": t_assets["detailmaps"],
        "cm_south_up": t_assets["cm_south_up"],
        "groundhemi_dds": t_assets["groundhemi_dds"],
        "ingamemap_dds": t_assets["ingamemap_dds"],
        "compiled_roads_con": compiled_roads_con,
        "road_meshes": road_meshes,
        "roads": roads,
        "rail_siding_spots": rail_siding_spots,
        "so": v2_so,
        "sky": v2_sky,
        "terrain": v2_terrain,
    }

    variants = [
        {
            "level_id": "slovenia_golovec_ww2",
            "display_name": "Ljubljana 1945 - Golovec Pre-Dawn",
            "briefing": (
                "May 7-9, 1945, 03:30 AM, southeastern Ljubljana. Units of the 7th Slovenian Corps "
                "(Gubceva and Levstikova brigades) and the 29th Herzegovinian Division launch the final "
                "pre-dawn breakthrough from Golovec and Dobrunje Ridge against the fortified Zica "
                "barbed-wire and bunker ring held by the Axis Ljubljana rearguard (Wehrmacht/SS-Police). "
                "Breach the Zadvor bunkers, storm Papirnica Vevce paper mill and Vevce East, and sever "
                "the northern retreat across the Ljubljanica bridges toward Papirniski trg."
            ),
            "banner_title": "LJUBLJANA, MAY 1945: BREAKTHROUGH AT GOLOVEC",
            "banner_sub": "May 9, 1945 (03:30 AM Pre-Dawn)  |  7th Slovenian Corps & 29th Div.  vs  Axis Rearguard",
            "banner_legend": "PARTISANS: 1 Flag (Golovec HQ, higher tickets)   |   AXIS: 5 Fortified Flags (Zadvor, Papirnica Vevce & Bridges)",
            "is_predawn": True,
            "is_breakthrough": True,
        },
        {
            "level_id": "slovenia_golovec_ww2_day",
            "display_name": "Ljubljana 1945 - Golovec Daylight",
            "briefing": (
                "May 8, 1945, daylight battle across southeastern Ljubljana. Yugoslav Partisan forces "
                "(7th Slovenian Corps and 29th Herzegovinian Division) clash with the Axis Ljubljana "
                "rearguard across the 30 km Zica barbed-wire and bunker perimeter spanning Golovec, "
                "Dobrunje, Sv. Urh, Zadvor, Papirnica Vevce, Papirniski trg, and the three Ljubljanica "
                "bridges. Balanced Head-On Conquest on authentic 1:1 GURS LiDAR terrain."
            ),
            "banner_title": "LJUBLJANA, MAY 1945: GOLOVEC & LJUBLJANICA",
            "banner_sub": "May 8, 1945 (Daylight Conquest)  |  Yugoslav Partisans (NOVJ)  vs  Axis Rearguard",
            "banner_legend": "BALANCED CONQUEST: Golovec - Dobrunje (NOVJ)  |  Zadvor & Papirnica Vevce  |  Vevce North Bank (Axis)",
            "is_predawn": False,
            "is_breakthrough": False,
        },
    ]

    for v in variants:
        build_variant(v, templates, client_meshes, incs, v2_data)

    launcher = "/media/ator/Tera/Bf2/launch_slovenia_ww2.sh"
    with open(launcher, "w") as f:
        f.write("""#!/usr/bin/env bash
set -euo pipefail
export WINEPREFIX="${WINEPREFIX:-/media/ator/Tera/Bf2/wineprefix}"
export TMPDIR="${TMPDIR:-/media/ator/Tera/Bf2/tmp}"
export WINEDLLOVERRIDES="d3d9=n,b;dinput8=n,b"
export DXVK_STATE_CACHE_PATH="/media/ator/Tera/Bf2/tmp/dxvk_cache"
export DXVK_LOG_LEVEL=warn
export WINEDEBUG=-all
cd "/media/ator/Tera/Bf2/FH2_Standalone"
exec wine ForgottenHope2.exe +modPath mods/fh2 +menu 1 +restart 1 +playerName Subsubl +fullscreen 0 +szx 1280 +szy 720 "$@"
""")
    os.chmod(launcher, 0o755)
    print(f"\nDONE! Built and deployed both May 1945 levels. Launcher: {launcher}")


if __name__ == "__main__":
    main()
