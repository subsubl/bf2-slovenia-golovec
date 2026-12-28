#!/usr/bin/env python3
"""
Build and localize `slovenia_golovec_ww2` for Forgotten Hope 2 (Refractor 2 WWII mod):
  Ljubljana 1944: Golovec & Ljubljanica — Yugoslav Partisans (NOVJ) vs Axis Forces (Wehrmacht).

Reuses the verified 1:1 2km x 2km GURS LiDAR terrain, 6-layer PR-style detailmaps, colormap,
roads, and the compiled unified 1-island binary bot navmesh from `slovenia_golovec_v2`.

Custom WWII historical flags (Yugoslav Partisan tricolor w/ red star vs clean Wehrmacht
Balkenkreuz / Iron Cross — no swastika) are mounted strictly per-level via `ClientArchives.con`
without altering stock FH2 archives.
"""

import io
import math
import os
import re
import shutil
import struct
import sys
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

WORKSPACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V2_DIR = os.path.join(WORKSPACE, "levels", "slovenia_golovec_v2")
V2_SRV = os.path.join(V2_DIR, "server.zip")
V2_CLI = os.path.join(V2_DIR, "client.zip")

OUT_DIR = os.path.join(WORKSPACE, "levels", "slovenia_golovec_ww2")
FH2_ROOT = "/media/ator/Tera/Bf2/FH2_Standalone"
FH2_MOD = os.path.join(FH2_ROOT, "mods", "fh2")
DEPLOY_DIR = os.path.join(FH2_MOD, "levels", "slovenia_golovec_ww2")
BF2_MOD = "/media/ator/Tera/Bf2/Battlefield 2/mods/bf2"

LEVEL_ID = "slovenia_golovec_ww2"
SEA_WATER_LEVEL = 269.50

# Reuse V2's verified DXT5 encoder helper for DDS flags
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
        124,           # dwSize
        0x0002100F,    # CAPS | HEIGHT | WIDTH | PITCH | PIXELFORMAT
        h,
        w,
        w * 4,         # dwPitchOrLinearSize
        0,             # dwDepth
        1,             # dwMipMapCount
        b"\x00" * 44,
        32,            # pf dwSize
        0x00000041,    # DDPF_RGB | DDPF_ALPHAPIXELS
        0,             # fourCC
        32,            # dwRGBBitCount
        0x00FF0000,    # R mask
        0x0000FF00,    # G mask
        0x000000FF,    # B mask
        0xFF000000,    # A mask
    )
    # Append dwCaps..dwReserved2 (20 bytes) to reach 128-byte header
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
    dr.rectangle([0, 0, w, b1], fill=(22, 62, 152, 255))       # Blue
    dr.rectangle([0, b1, w, b2], fill=(238, 236, 228, 255))    # White
    dr.rectangle([0, b2, w, h], fill=(190, 28, 32, 255))       # Red
    # Slight pole binding stripe on left edge for 3D cloth
    if cloth_shade:
        dr.rectangle([0, 0, max(12, w // 28), h], fill=(168, 158, 138, 255))
    # Centered red star with subtle gold outline (classic NOVJ Partisan flag)
    r_out = min(w, h) * 0.24
    r_in = r_out * 0.39
    draw_star(dr, w * 0.52 if cloth_shade else w * 0.5, h * 0.5, r_out * 1.07, r_in * 1.07, fill=(215, 178, 56, 255))
    draw_star(dr, w * 0.52 if cloth_shade else w * 0.5, h * 0.5, r_out, r_in, fill=(202, 22, 26, 255))
    if cloth_shade:
        # Subtle woven cloth darkening/folds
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
    # Subtle Wehrmacht field-grey / charcoal battle flag with dark crimson border bands
    dr.rectangle([0, 0, w, h], fill=(74, 78, 72, 255))
    bw = max(4, h // 10)
    dr.rectangle([0, 0, w, bw], fill=(138, 28, 28, 255))
    dr.rectangle([0, h - bw, w, h], fill=(138, 28, 28, 255))
    if cloth_shade:
        dr.rectangle([0, 0, max(12, w // 28), h], fill=(158, 152, 138, 255))
    cx = w * (0.52 if cloth_shade else 0.5)
    cy = h * 0.5
    # White circular/square shield behind Balkenkreuz
    arm_len = min(w, h) * 0.34
    arm_w = arm_len * 0.28
    border = max(3, arm_w * 0.28)
    # White outer Balkenkreuz
    dr.rectangle([cx - arm_len, cy - arm_w - border, cx + arm_len, cy + arm_w + border], fill=(238, 236, 228, 255))
    dr.rectangle([cx - arm_w - border, cy - arm_len, cx + arm_w + border, cy + arm_len], fill=(238, 236, 228, 255))
    # Inner black cross bars
    dr.rectangle([cx - arm_len + border, cy - arm_w * 0.65, cx + arm_len - border, cy + arm_w * 0.65], fill=(22, 22, 22, 255))
    dr.rectangle([cx - arm_w * 0.65, cy - arm_len + border, cx + arm_w * 0.65, cy + arm_len - border], fill=(22, 22, 22, 255))
    # Clean crisp white inner ticks separating black center
    dr.rectangle([cx - arm_w * 0.28, cy - arm_w * 0.28, cx + arm_w * 0.28, cy + arm_w * 0.28], fill=(22, 22, 22, 255))
    if cloth_shade:
        arr = np.array(img, dtype=np.float32)
        xs = np.linspace(0, 6 * math.pi, w)[None, :, None]
        wave = 0.90 + 0.08 * np.sin(xs)
        arr[:, :, :3] = np.clip(arr[:, :, :3] * wave, 0, 255)
        img = Image.fromarray(arr.astype(np.uint8), "RGBA")
    return img


def build_custom_flag_archives():
    """Build per-level custom_client.zip & custom_menu_client.zip with Partisan & Axis flags."""
    with zipfile.ZipFile(os.path.join(FH2_MOD, "objects_statics_client_common.zip"), "r") as z:
        flag4_base = np.array(Image.open(io.BytesIO(z.read("StaticObjects/common/textures/flag4_c.dds"))).convert("RGBA"))
        flag2_base = np.array(Image.open(io.BytesIO(z.read("StaticObjects/common/textures/flag2_c.dds"))).convert("RGBA"))

    # Replace top band y=[0:288] (512x288) while keeping rest of FH2 atlas intact
    yu_band = np.array(make_partisan_flag_image(512, 288, cloth_shade=True))
    ax_band = np.array(make_axis_balkenkreuz_image(512, 288, cloth_shade=True))
    flag4_mod = flag4_base.copy()
    flag4_mod[0:288, :, :] = yu_band
    flag2_mod = flag2_base.copy()
    flag2_mod[0:288, :, :] = ax_band

    custom_cli_path = os.path.join(OUT_DIR, "custom_client.zip")
    with zipfile.ZipFile(custom_cli_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("staticobjects/common/textures/flag4_c.dds", make_dxt5_dds(flag4_mod))
        z.writestr("staticobjects/common/textures/flag2_c.dds", make_dxt5_dds(flag2_mod))

    # Build HUD scoreboard (96x96) and minimap (64x64) flag icons
    yu_96 = make_bgra8888_dds(make_partisan_flag_image(96, 96, cloth_shade=False))
    ax_96 = make_bgra8888_dds(make_axis_balkenkreuz_image(96, 96, cloth_shade=False))
    yu_64 = make_bgra8888_dds(make_partisan_flag_image(64, 64, cloth_shade=False))
    ax_64 = make_bgra8888_dds(make_axis_balkenkreuz_image(64, 64, cloth_shade=False))

    custom_menu_path = os.path.join(OUT_DIR, "custom_menu_client.zip")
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
                    # Also index explicit ObjectTemplate.create names inside vehicle/soldier/kit files
                    if any(nl.startswith(p) for p in ("vehicles/", "soldiers/", "kits/")):
                        try:
                            txt = z.read(n).decode("latin1", errors="ignore")
                            for m in re.finditer(
                                r"ObjectTemplate\.create\s+(?:PlayerControlObject|DestroyableObject|Kit|Soldier)\s+(\S+)",
                                txt, re.I
                            ):
                                templates.add(m.group(1).lower())
                        except Exception:
                            pass
    # Also scan .inc files in FH2 objects_server.zip for Kit template names
    with zipfile.ZipFile(os.path.join(FH2_MOD, "objects_server.zip"), "r") as z:
        for n in z.namelist():
            if n.lower().startswith("kits/") and n.lower().endswith(".inc"):
                txt = z.read(n).decode("latin1", errors="ignore")
                for m in re.finditer(r"ObjectTemplate\.create\s+Kit\s+(\S+)", txt, re.I):
                    templates.add(m.group(1).lower())
    return templates, incs


def generate_ww2_loadmap(src_png: str, out_dir: str, cps: list):
    """Create archival WWII tactical loadmap and menumaps from V2 orthophoto/minimap."""
    base = Image.open(src_png).convert("RGB").resize((800, 600), Image.Resampling.LANCZOS)
    arr = np.array(base, dtype=np.float32)
    # Subtle warm 1944 archival military topo tint
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    arr[:, :, 0] = np.clip(arr[:, :, 0] * 0.72 + lum * 0.34, 0, 255)
    arr[:, :, 1] = np.clip(arr[:, :, 1] * 0.72 + lum * 0.28, 0, 255)
    arr[:, :, 2] = np.clip(arr[:, :, 2] * 0.58 + lum * 0.22, 0, 255)
    img = Image.fromarray(arr.astype(np.uint8), "RGB")
    dr = ImageDraw.Draw(img, "RGBA")

    # Header banner
    dr.rectangle([0, 0, 800, 62], fill=(22, 24, 18, 210))
    dr.rectangle([0, 62, 800, 65], fill=(168, 42, 34, 255))
    try:
        font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
        font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 13)
        font_xs = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 11)
    except Exception:
        font_lg = font_sm = font_xs = ImageFont.load_default()

    dr.text((18, 10), "LJUBLJANA 1944: GOLOVEC & LJUBLJANICA", fill=(242, 232, 200, 255), font=font_lg)
    dr.text((18, 38), "Yugoslav Partisans (NOVJ)  vs  Axis Forces (Wehrmacht)   |   1:1 Scale 2km x 2km", fill=(210, 198, 165, 255), font=font_xs)

    # Bottom legend
    dr.rectangle([0, 560, 800, 600], fill=(22, 24, 18, 200))
    dr.text((18, 572), "PARTISAN HQ: Golovec Ridge   |   KEY BRIDGES: Fuzine, Vevce, Zadvor   |   AXIS HQ: Fuzine North Bank", fill=(228, 218, 185, 255), font=font_xs)

    os.makedirs(out_dir, exist_ok=True)
    img.save(os.path.join(out_dir, "loadmap.png"))

    # Menumaps (512x512) with CP markers
    mm = Image.open(src_png).convert("RGB").resize((512, 512), Image.Resampling.LANCZOS)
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


def write_utxt_localization(cps: list):
    """Write dedicated UTF-16LE BOM localization file into FH2 localization/english/."""
    loc_dir = os.path.join(FH2_MOD, "localization", "english")
    os.makedirs(loc_dir, exist_ok=True)
    utxt_path = os.path.join(loc_dir, f"{LEVEL_ID}.utxt")

    entries = [
        (f"HUD_LEVELNAME_{LEVEL_ID}", "Ljubljana 1944: Golovec & Ljubljanica"),
        (
            f"LOADINGSCREEN_MAPDESCRIPTION_{LEVEL_ID}",
            "Autumn 1944, southeastern Ljubljana, Slovenia. Yugoslav Partisan (NOVJ) detachments descend from the forested ridges of Golovec to seize Zadvor and force a crossing over the three bridges of the Ljubljanica river against fortified Axis Wehrmacht defenders holding Papirnica Vevce and Grad Fuzine. Authentic 1:1 scale 2km x 2km GURS LiDAR terrain.",
        ),
    ]
    for cp_id, cp_key, label, wx, wz, team in cps:
        entries.append((cp_key, label))

    lines = [f"{k}\x1b\x1b{v}\x1b\x1b" for k, v in entries]
    content = "\r\n".join(lines) + "\r\n"
    with open(utxt_path, "wb") as f:
        f.write(b"\xff\xfe" + content.encode("utf-16-le"))
    print(f"Wrote FH2 UTF-16LE localization: {utxt_path} ({len(entries)} entries)")


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    info_dir = os.path.join(OUT_DIR, "info")
    os.makedirs(info_dir, exist_ok=True)

    print("1) Indexing FH2 + BF2 mounted server templates...")
    templates, incs = find_mounted_template_names()
    print(f"   Indexed {len(templates)} templates and {len(incs)} .inc files")

    # Verified Team 1 (Yugoslav Partisans NOVJ) & Team 2 (Axis Wehrmacht) kits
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
    for slot, kit, soldier, inc in team1_kits + team2_kits:
        assert kit.lower() in templates, f"Missing kit template: {kit}"
        assert soldier.lower() in templates, f"Missing soldier template: {soldier}"
        assert inc.lower() in incs, f"Missing kit .inc: {inc}"

    # Verify WWII vehicles & emplacements (team 1 = Partisans, team 2 = Axis)
    ww2_vehicles = {
        "tank":     ("t34_85_early",     "pzivh"),
        "apc":      ("m3_halftrack",     "sdkfz251_d"),
        "jeep":     ("willysmb_us",      "kubelwagen"),
        "scout":    ("ba_64m",           "bmw_r75"),
        "truck":    ("studebaker_us6",   "opelblitz_flak38"),
        "aa":       ("zis3_static",      "flakvierling38"),
        "at":       ("zis3_static",      "pak40_static"),
        "boat":     ("sturmboot39",      "sturmboot39"),
    }
    for role, (v1, v2) in ww2_vehicles.items():
        assert v1.lower() in templates, f"Missing team1 {role} vehicle: {v1}"
        assert v2.lower() in templates, f"Missing team2 {role} vehicle: {v2}"

    # 6 dry Control Points with Slovenian/English localized names
    cps = [
        (1, f"CP_64_{LEVEL_ID}_partisan_hq",   "Golovec Partisan HQ (Stab NOVJ)",   -150.0, -680.0, 1),
        (2, f"CP_64_{LEVEL_ID}_zadvor",        "Zadvor Village",                     360.0, -520.0, 0),
        (3, f"CP_64_{LEVEL_ID}_zadvor_bridge", "Zadvor Bridge (Most Zadvor)",        340.0, -140.0, 0),
        (4, f"CP_64_{LEVEL_ID}_vevce_mill",    "Papirnica Vevce (Paper Mill)",       110.0,  440.0, 0),
        (5, f"CP_64_{LEVEL_ID}_grad_fuzine",   "Grad Fuzine (Axis Garrison)",       -190.0,  545.0, 0),
        (6, f"CP_64_{LEVEL_ID}_axis_hq",       "Fuzine North Bank (Axis HQ)",       -120.0,  810.0, 2),
    ]

    with zipfile.ZipFile(V2_SRV, "r") as z:
        hp = np.frombuffer(z.read("HeightmapPrimary.raw"), dtype=np.uint16).reshape(1025, 1025) * 0.01
        v2_so = z.read("StaticObjects.con").decode("latin1")
        v2_sky = z.read("Sky.con")
        v2_water = z.read("Water.con")
        v2_terrain = z.read("Terrain.con").decode("latin1")

    def sample_h(wx: float, wz: float) -> float:
        c = int(round((wx + 1024.0) / 2.0))
        r = int(round((wz + 1024.0) / 2.0))
        return float(hp[max(0, min(1024, r)), max(0, min(1024, c))])

    for cp_id, cp_key, label, wx, wz, team in cps:
        th = sample_h(wx, wz)
        assert th >= SEA_WATER_LEVEL + 0.5, f"CP {cp_key} is underwater/too low: {th:.2f}m"
        print(f"   CP {cp_id}: {label:34s} ({wx:6.1f}, {th:6.2f}, {wz:6.1f}) team={team}")

    # 2) Build custom per-level flag archives (Partisan tricolor w/ red star vs Wehrmacht Balkenkreuz)
    print("2) Building custom WWII flag archives...")
    custom_cli, custom_menu = build_custom_flag_archives()

    # 3) Upgrade StaticObjects.con props to authentic FH2 WWII fortifications
    static_remap = {
        "mi_sandbags_circle_half": "sandbg_6m",
        "concretebarrier": "hedgehog",
    }
    for old_t, new_t in static_remap.items():
        assert new_t.lower() in templates, f"Missing FH2 static remap target: {new_t}"
    ww2_so = v2_so
    for old_t, new_t in static_remap.items():
        ww2_so = re.sub(rf"(Object\.create\s+){old_t}\b", rf"\g<1>{new_t}", ww2_so)

    # Add extra WWII defensive props around bridges & Grad Fuzine
    extra_props = [
        ("barbedfence2", -210.0, 560.0, 25.0),
        ("barbedfence2", -222.0, 566.0, 25.0),
        ("hedgehog",     -226.0, 565.0, 116.0),
        ("hedgehog",     -99.0,  570.0, 6.8),
        ("hedgehog",     -94.0,  570.0, 6.8),
        ("dragonteeth_1a", 352.0, -104.0, 12.0),
        ("dragonteeth_1a", 360.0, -102.0, 12.0),
        ("dragonteeth_1a", 368.0, -100.0, 12.0),
        ("sandbg_6m",    106.0,  432.0, 45.0),
        ("sandbg_6m",    118.0,  438.0, -45.0),
    ]
    extra_lines = ["\r\nrem *** WWII Fortifications (Grad Fuzine, Vevce, Zadvor Bridge) ***"]
    for tpl, px, pz, pyaw in extra_props:
        assert tpl.lower() in templates, f"Missing extra FH2 prop: {tpl}"
        py = sample_h(px, pz)
        extra_lines.append(f"Object.create {tpl}")
        extra_lines.append(f"Object.absolutePosition {px:.3f}/{py:.3f}/{pz:.3f}")
        extra_lines.append(f"Object.rotation {pyaw:.1f}/0.0/0.0")
        extra_lines.append("Object.layer 1")
    ww2_so = ww2_so.rstrip() + "\r\n" + "\r\n".join(extra_lines) + "\r\n"

    # 4) Build tmp.con + ClientArchives.con (exact FH2 convention from dukla_pass & cmp_berlin)
    client_archives_con = (
        f"fileManager.mountArchive levels/{LEVEL_ID}/custom_client.zip Objects\r\n"
        f"fileManager.mountArchive levels/{LEVEL_ID}/custom_menu_client.zip Menu\r\n"
    ).encode("latin1")

    tmp_lines = [
        "rem $fh2_donotread",
        "rem *** KIT LOADERS ***",
    ]
    for _, _, _, inc in sorted(team1_kits + team2_kits, key=lambda x: x[3]):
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

    # 5) Build Init.con
    init_lines = [
        "rem *** Ljubljana 1944: Golovec & Ljubljanica (Forgotten Hope 2) ***",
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
        f"Undergrowth.load Levels\\{LEVEL_ID}\\",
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
        f"Undergrowth.load Levels\\{LEVEL_ID}\\",
        "run Overgrowth/Overgrowth.con",
        "run Overgrowth/OvergrowthCollision.con",
        "run AmbientObjects.con",
        "run Water.con",
        "",
        "endIf",
        "",
        "rem *** Team 1 = Yugoslav Partisans (NOVJ), Team 2 = Axis Forces (Wehrmacht) ***",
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
        "GameLogic.MaximumLevelViewDistance 950",
        "",
        "gameLogic.setDefaultNumberOfTicketsEx 16 1 200",
        "gameLogic.setDefaultNumberOfTicketsEx 16 2 200",
        "gameLogic.setDefaultNumberOfTicketsEx 32 1 300",
        "gameLogic.setDefaultNumberOfTicketsEx 32 2 300",
        "gameLogic.setDefaultNumberOfTicketsEx 64 1 450",
        "gameLogic.setDefaultNumberOfTicketsEx 64 2 450",
        "gameLogic.setDefaultNumberOfTicketsEx 128 1 50",
        "gameLogic.setDefaultNumberOfTicketsEx 128 2 50",
        "gameLogic.setDefaultTimeToNextAIWave 6",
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

    # 6) Build WWII GameplayObjects.con (Conquest, Co-Op, SP1)
    gpo = [
        "rem *** Ljubljana 1944: Golovec & Ljubljanica (Partisans vs Axis) ***",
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
        y = SEA_WATER_LEVEL + 0.35 if water else sample_h(x, z) + 0.35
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

    # Vehicles & emplacements grounded safely around each CP
    add_spawner("WW2_Partisan_Tank",  1, "t34_85_early", "pzivh", -136.0, -668.0, 15.0)
    add_spawner("WW2_Partisan_APC",   1, "m3_halftrack", "sdkfz251_d", -164.0, -668.0, 15.0)
    add_spawner("WW2_Partisan_Jeep",  1, "willysmb_us",  "kubelwagen", -132.0, -692.0, 0.0)
    add_spawner("WW2_Partisan_Scout", 1, "ba_64m",       "bmw_r75", -168.0, -692.0, 0.0)
    add_spawner("WW2_Partisan_AA",    1, "zis3_static",  "flakvierling38", -124.0, -682.0, 0.0)

    add_spawner("WW2_Zadvor_Truck",   2, "studebaker_us6", "opelblitz_flak38", 348.0, -514.0, 10.0)
    add_spawner("WW2_Zadvor_AT",      2, "zis3_static",    "pak40_static", 368.0, -532.0, 0.0)

    add_spawner("WW2_Bridge_AT",      3, "zis3_static",    "pak40_static", 340.0, -124.0, 12.0)
    add_spawner("WW2_Bridge_Jeep",    3, "willysmb_us",    "kubelwagen", 326.0, -150.0, 12.0)

    add_spawner("WW2_Vevce_Scout",    4, "ba_64m",         "bmw_r75", 102.0, 428.0, 0.0)
    add_spawner("WW2_Vevce_AA",       4, "zis3_static",    "flakvierling38", 122.0, 450.0, 180.0)

    add_spawner("WW2_Grad_AT",        5, "zis3_static",    "pak40_static", -198.0, 559.0, 180.0)
    add_spawner("WW2_Grad_Jeep",      5, "willysmb_us",    "kubelwagen", -176.0, 540.0, 180.0)

    add_spawner("WW2_Axis_Tank",      6, "t34_85_early",   "pzivh", -104.0, 798.0, 180.0)
    add_spawner("WW2_Axis_APC",       6, "m3_halftrack",   "sdkfz251_d", -134.0, 798.0, 180.0)
    add_spawner("WW2_Axis_Truck",     6, "studebaker_us6", "opelblitz_flak38", -96.0, 824.0, 180.0)
    add_spawner("WW2_Axis_AA",        6, "zis3_static",    "flakvierling38", -142.0, 824.0, 180.0)

    # River Ljubljanica WWII Sturmboot39 assault boats (water-level launch points)
    add_spawner("WW2_Boat_Grad",      5, "sturmboot39", "sturmboot39", -240.0, 586.0, 90.0, water=True)
    add_spawner("WW2_Boat_Zadvor",    3, "sturmboot39", "sturmboot39",  370.0, -76.0, 12.0, water=True)

    # Control Points
    for cp_id, cp_key, label, wx, wz, team in cps:
        wy = sample_h(wx, wz)
        gpo.extend([
            f"ObjectTemplate.create ControlPoint {cp_key}",
            f"ObjectTemplate.activeSafe ControlPoint {cp_key}",
            "ObjectTemplate.modifiedByUser \"ww2\"",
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

    # Dry infantry spawn points around each Control Point (6 per CP = 36 total)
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

    # 7) Stock FH2 AI.ai and StrategicAreas.ai matching WWII CP names & bridge waypoints
    ai_ai = (
        "rem ************** LEVEL SPECIFIC AI SETTINGS ***************************\r\n"
        "\r\n"
        "aiSettings.setViewDistance 260\r\n"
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

    nbr_map = {
        1: [2, 5],
        2: [1, 3],
        3: [2, 4],
        4: [3, 5, 6],
        5: [1, 4, 6],
        6: [4, 5],
    }
    key_by_id = {c[0]: c[1] for c in cps}
    sa_lines = ["rem *** Create strategic areas ***"]
    for cp_id, cp_key, label, wx, wz, team in cps:
        sa_lines.append(f"aiStrategicArea.createFromControlPoint {cp_key} {500 + cp_id} 50")
        sa_lines.append("aiStrategicArea.layer 6")
        sa_lines.append("")
    for cp_id, cp_key, label, wx, wz, team in cps:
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

    # 8) Rewrite Terrain.con path references from v2 -> ww2
    ww2_terrain = v2_terrain.replace("slovenia_golovec_v2", LEVEL_ID).encode("latin1")

    # 9) Pack server.zip (reusing V2 HeightmapPrimary.raw, CompiledRoads.con, compiled binary navmesh, etc.)
    print("3) Packing slovenia_golovec_ww2/server.zip...")
    out_srv = os.path.join(OUT_DIR, "server.zip")
    skip_exact = {
        "init.con", "init.con.bak", "tmp.con", "clientarchives.con", "staticobjects.con",
        "terrain.con", "gameplayobjects.con", "ai/ai.ai", "ai/strategicareas.ai",
    }
    with zipfile.ZipFile(V2_SRV, "r") as zin, zipfile.ZipFile(out_srv, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        seen = set()
        for item in zin.infolist():
            low = item.filename.lower().replace("\\", "/")
            if low in skip_exact or low.startswith("gamemodes/"):
                continue
            if low in seen:
                continue
            seen.add(low)
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("Init.con", init_con)
        zout.writestr("tmp.con", tmp_con)
        zout.writestr("ClientArchives.con", client_archives_con)
        zout.writestr("StaticObjects.con", ww2_so.encode("latin1"))
        zout.writestr("Terrain.con", ww2_terrain)
        zout.writestr("GameplayObjects.con", gpo_bytes)
        zout.writestr("ai/AI.ai", ai_ai)
        zout.writestr("AI/StrategicAreas.ai", sa_bytes)
        for mode in ("gpm_cq", "gpm_coop", "sp1"):
            for sz in ("16", "32", "64"):
                zout.writestr(f"GameModes/{mode}/{sz}/GamePlayObjects.con", gpo_bytes)
                if mode in ("gpm_coop", "sp1"):
                    zout.writestr(f"GameModes/{mode}/{sz}/AI/StrategicAreas.ai", sa_bytes)

    # 10) Copy/link client.zip (reuses exact 1:1 terrain textures, 128 normalized detailmaps, colormap, roads!)
    print("4) Packaging slovenia_golovec_ww2/client.zip...")
    out_cli = os.path.join(OUT_DIR, "client.zip")
    shutil.copy2(V2_CLI, out_cli)

    # 11) Generate Info/*.desc, loadmap.png, menumaps, and UTF-16LE FH2 localization
    print("5) Generating WWII Info descriptor, loadmap, menumaps, and localization...")
    desc_xml = f"""<map>
	<name> Ljubljana 1944: Golovec &amp; Ljubljanica </name>
	<briefing locid="LOADINGSCREEN_MAPDESCRIPTION_{LEVEL_ID}">Autumn 1944, southeastern Ljubljana, Slovenia. Yugoslav Partisan (NOVJ) detachments descend from Golovec Ridge across Zadvor and the three Ljubljanica bridges against fortified Axis Wehrmacht defenders holding Papirnica Vevce and Grad Fuzine.</briefing>
	<music> common/sound/menu/music/a_snipers_war.ogg </music>
	<modes>
		<mode type="gpm_cq">
			<maptype ai="1" players="16" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Conquest along the Ljubljanica</maptype>
			<maptype ai="1" players="32" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Conquest along the Ljubljanica</maptype>
			<maptype ai="1" players="64" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Conquest along the Ljubljanica</maptype>
		</mode>
		<mode type="gpm_coop">
			<maptype ai="1" players="16" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Co-Op Partisans vs Axis</maptype>
			<maptype ai="1" players="32" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Co-Op Partisans vs Axis</maptype>
			<maptype ai="1" players="64" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Co-Op Partisans vs Axis</maptype>
		</mode>
		<mode type="sp1">
			<maptype ai="1" players="16" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Singleplayer Partisans vs Axis</maptype>
			<maptype ai="1" players="32" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Singleplayer Partisans vs Axis</maptype>
			<maptype ai="1" players="64" type="headon" locid="GAMEMODE_DESCRIPTION_headon">Singleplayer Partisans vs Axis</maptype>
		</mode>
	</modes>
</map>
"""
    with open(os.path.join(info_dir, f"{LEVEL_ID}.desc"), "w") as f:
        f.write(desc_xml)

    # Use V2 Info/loadmap.png as base for WWII archival loadmap + menumaps
    v2_loadmap = os.path.join(V2_DIR, "Info", "loadmap.png")
    if not os.path.exists(v2_loadmap):
        v2_loadmap = os.path.join(V2_DIR, "Info", "gpm_cq_64_menumap.png")
    if os.path.exists(v2_loadmap):
        generate_ww2_loadmap(v2_loadmap, info_dir, cps)
    else:
        # Fallback: extract ingameMap.dds from client.zip
        with zipfile.ZipFile(V2_CLI, "r") as z:
            d = z.read("Hud/Minimap/ingameMap.dds")
            tmp_png = os.path.join(info_dir, "_base.png")
            Image.open(io.BytesIO(d)).save(tmp_png)
        generate_ww2_loadmap(tmp_png, info_dir, cps)
        os.remove(tmp_png)

    write_utxt_localization(cps)

    # 12) Deploy into FH2 levels folder
    print(f"6) Deploying to {DEPLOY_DIR} ...")
    os.makedirs(os.path.join(DEPLOY_DIR, "info"), exist_ok=True)
    shutil.copy2(out_srv, os.path.join(DEPLOY_DIR, "server.zip"))
    shutil.copy2(out_cli, os.path.join(DEPLOY_DIR, "client.zip"))
    shutil.copy2(custom_cli, os.path.join(DEPLOY_DIR, "custom_client.zip"))
    shutil.copy2(custom_menu, os.path.join(DEPLOY_DIR, "custom_menu_client.zip"))
    for fn in os.listdir(info_dir):
        shutil.copy2(os.path.join(info_dir, fn), os.path.join(DEPLOY_DIR, "info", fn))

    # 13) Create launcher helper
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
    print(f"Created launcher: {launcher}")
    print("DONE! Built and deployed slovenia_golovec_ww2.")


if __name__ == "__main__":
    main()
