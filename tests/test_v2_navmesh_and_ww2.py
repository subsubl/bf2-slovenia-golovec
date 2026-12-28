"""
Automated pytest suite for:
  - Compiled unified binary bot navmeshes (`slovenia_golovec_v2`, `slovenia_golovec_ww2`,
    `slovenia_golovec_ww2_day`)
  - Historical May 1945 Ljubljana Forgotten Hope 2 levels (`slovenia_golovec_ww2` pre-dawn
    asymmetric breakthrough & `slovenia_golovec_ww2_day` daylight Head-On Conquest)
  - `mapdata.py` sequential Push logic, kit limits, WWII weapon pickup crates,
    custom per-level flags, UTF-16LE localization, and dry grounded coordinates.
"""

import ast
import io
import os
import re
import struct
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
import pytest
from PIL import Image

WORKSPACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEVELS_DIR = os.path.join(WORKSPACE, "levels")
FH2_MOD = "/media/ator/Tera/Bf2/FH2_Standalone/mods/fh2"
BF2_MOD = "/media/ator/Tera/Bf2/Battlefield 2/mods/bf2"
SEA_WATER_LEVEL = 269.50

NAVMESH_LEVELS = [
    "slovenia_golovec_v2",
    "slovenia_golovec_ww2",
    "slovenia_golovec_ww2_day",
]

WW2_LEVELS = [
    ("slovenia_golovec_ww2", {1: 1, 2: 5}, "460", True),
    ("slovenia_golovec_ww2_day", {0: 4, 1: 1, 2: 1}, "950", False),
]


WW2_FORBIDDEN_TEMPLATES = {
    # Fake Grad Fuzine Castle & weir
    "chateaux",
    "crete_castle_tower1",
    "crete_castle_tower2",
    "crete_castle_10m_gate",
    "crete_castle_10m",
    "dam_ironbridge_part2",
    "chpowerstation",
    # Modern vanilla BF2 buildings & streetlights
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
    "lamp_post",
    "cablepole",
    "antennamast",
}


def _load_osm_building_centers() -> np.ndarray:
    """Load real OSM building centroids & polygon vertices inside V2 D96/TM coordinates."""
    import glob
    from pyproj import Transformer

    tf = Transformer.from_crs("EPSG:4326", "EPSG:3794", always_xy=True)
    oe, on = 468678.0, 100466.0
    nodes = {}
    pts_out = []
    seen = set()
    for xp in sorted(glob.glob(os.path.join(WORKSPACE, ".osm_cache", "osm_*.xml"))):
        root = ET.parse(xp).getroot()
        for n in root.findall("node"):
            nid = n.attrib["id"]
            if nid not in nodes:
                e, nn = tf.transform(float(n.attrib["lon"]), float(n.attrib["lat"]))
                nodes[nid] = (e - oe, nn - on)
        for w in root.findall("way"):
            wid = w.attrib["id"]
            if wid in seen:
                continue
            tags = {t.attrib["k"]: t.attrib["v"] for t in w.findall("tag")}
            if "building" not in tags and tags.get("amenity") != "place_of_worship":
                continue
            seen.add(wid)
            wpts = [nodes[nd.attrib["ref"]] for nd in w.findall("nd") if nd.attrib["ref"] in nodes]
            if len(wpts) >= 3:
                cx = sum(p[0] for p in wpts) / len(wpts)
                cz = sum(p[1] for p in wpts) / len(wpts)
                if abs(cx) <= 1020 and abs(cz) <= 1020:
                    pts_out.append((cx, cz))
                    # Include polygon vertices so sub-halls packed inside large industrial complexes match cleanly
                    for px, pz in wpts:
                        pts_out.append((px, pz))
    return np.array(pts_out, dtype=np.float64)


def _sample_height(hp: np.ndarray, wx: float, wz: float) -> float:
    c = int(round((wx + 1024.0) / 2.0))
    r = int(round((wz + 1024.0) / 2.0))
    return float(hp[max(0, min(1024, r)), max(0, min(1024, c))])


@pytest.mark.parametrize("level_id", NAVMESH_LEVELS)
def test_binary_navmesh_headers_and_files(level_id: str):
    srv_zip = os.path.join(LEVELS_DIR, level_id, "server.zip")
    assert os.path.isfile(srv_zip), f"Missing {srv_zip}"
    with zipfile.ZipFile(srv_zip, "r") as z:
        names = set(z.namelist())
        names_lower = {n.lower().replace("\\", "/"): n for n in names}

        for fn in ("Infantry.qtr", "Infantry.clb", "Vehicle.qtr", "Vehicle.clb", "AerialHeighMap.ahm"):
            key = f"aipathfinding/{fn.lower()}"
            assert key in names_lower, f"{level_id} missing AIPathFinding/{fn}"

        inf_qtr = z.read(names_lower["aipathfinding/infantry.qtr"])
        inf_clb = z.read(names_lower["aipathfinding/infantry.clb"])
        veh_qtr = z.read(names_lower["aipathfinding/vehicle.qtr"])
        veh_clb = z.read(names_lower["aipathfinding/vehicle.clb"])
        ahm = z.read(names_lower["aipathfinding/aerialheighmap.ahm"])

        u0, u1 = struct.unpack_from("<II", inf_qtr, 0)
        assert u0 == 1 and u1 == 3, f"{level_id} Infantry.qtr expected 1 unified island v3, got ({u0}, {u1})"
        c0, c1 = struct.unpack_from("<II", inf_clb, 0)
        assert c0 == 5 and c1 >= 1000, f"{level_id} Infantry.clb invalid header ({c0}, {c1})"

        vu0, vu1 = struct.unpack_from("<II", veh_qtr, 0)
        assert vu0 == 1 and vu1 == 3, f"{level_id} Vehicle.qtr expected 1 unified island v3, got ({vu0}, {vu1})"
        vc0, vc1 = struct.unpack_from("<II", veh_clb, 0)
        assert vc0 == 5 and vc1 >= 300, f"{level_id} Vehicle.clb invalid header ({vc0}, {vc1})"

        cell_m, nx, ny = struct.unpack_from("<fII", ahm, 0)
        assert cell_m == 16.0 and nx == 128 and ny == 128
        assert len(ahm) == 20 + 128 * 128 * 2

        assert "ai/ai.ai" in names_lower
        ai_txt = z.read(names_lower["ai/ai.ai"]).decode("latin1")
        assert "ai.init 2" in ai_txt

        gpo32_key = names_lower["gamemodes/gpm_coop/32/gameplayobjects.con"]
        gpo32_txt = z.read(gpo32_key).decode("latin1")
        cp_id_map = {}
        for m in re.finditer(r"ObjectTemplate\.create\s+ControlPoint\s+(\S+)(.*?)(?=ObjectTemplate\.create|\Z)", gpo32_txt, re.S | re.I):
            cp_n, blk = m.group(1), m.group(2)
            idm = re.search(r"ObjectTemplate\.controlPointId\s+(\d+)", blk, re.I)
            if idm:
                cp_id_map[cp_n.lower()] = int(idm.group(1))
        assert cp_id_map, f"{level_id} found no ControlPoint IDs in gpm_coop/32/GamePlayObjects.con"

        for mode in ("gpm_coop", "sp1"):
            for sz in ("16", "32", "64"):
                sa_key = f"gamemodes/{mode}/{sz}/ai/strategicareas.ai"
                assert sa_key in names_lower, f"{level_id} missing {sa_key}"
                sa_txt = z.read(names_lower[sa_key]).decode("latin1")
                assert "aiStrategicArea.createFromControlPoint" in sa_txt
                assert "aiStrategicArea.addWayPoint" in sa_txt
                for sm in re.finditer(r"aiStrategicArea\.createFromControlPoint\s+(\S+)\s+(\d+)", sa_txt, re.I):
                    sname, sid = sm.group(1).lower(), int(sm.group(2))
                    assert sname in cp_id_map, f"{level_id} SA references unknown CP {sm.group(1)}"
                    assert sid == cp_id_map[sname], f"{level_id} SA {sm.group(1)} uses id {sid}, expected {cp_id_map[sname]}"
                if level_id.startswith("slovenia_golovec_ww2"):
                    assert "aiStrategicArea.layer 1" in sa_txt

        if level_id.startswith("slovenia_golovec_ww2"):
            gpo_coop = z.read(names_lower["gamemodes/gpm_coop/32/gameplayobjects.con"]).decode("latin1")
            assert "run /AIFixes/aifixes.con" in gpo_coop
            assert "ObjectTemplate.addTemplate flagpole" in gpo_coop
            assert "ObjectTemplate.geometry flagpole" not in gpo_coop
            cp_idx = gpo_coop.index("ObjectTemplate.create ControlPoint")
            before_cp = gpo_coop[:cp_idx]
            assert before_cp.lower().count("if v_arg1 == host") == before_cp.lower().count("endif"), (
                f"{level_id} ControlPoint templates must be outside `if v_arg1 == host`"
            )

        if level_id.startswith("slovenia_golovec_ww2"):
            for mode, sz in (("sp2", "32"), ("sp3", "64")):
                assert f"gamemodes/{mode}/{sz}/gameplayobjects.con" in names_lower, f"{level_id} missing {mode}/{sz} GPO"
                sa_key = f"gamemodes/{mode}/{sz}/ai/strategicareas.ai"
                assert sa_key in names_lower, f"{level_id} missing {sa_key}"
                sa_txt = z.read(names_lower[sa_key]).decode("latin1")
                assert "aiStrategicArea.createFromControlPoint" in sa_txt
                assert "aiStrategicArea.addWayPoint" in sa_txt
                if level_id.startswith("slovenia_golovec_ww2"):
                    assert "aiStrategicArea.layer 1" in sa_txt

        if level_id.startswith("slovenia_golovec_ww2"):
            gpo_coop = z.read(names_lower["gamemodes/gpm_coop/32/gameplayobjects.con"]).decode("latin1")
            assert "run /AIFixes/aifixes.con" in gpo_coop
            assert "ObjectTemplate.addTemplate flagpole" in gpo_coop
            assert "ObjectTemplate.geometry flagpole" not in gpo_coop
            cp_idx = gpo_coop.index("ObjectTemplate.create ControlPoint")
            before_cp = gpo_coop[:cp_idx]
            assert before_cp.lower().count("if v_arg1 == host") == before_cp.lower().count("endif"), (
                f"{level_id} ControlPoint templates must be outside `if v_arg1 == host`"
            )


@pytest.mark.parametrize("level_id,expect_teams,expect_view,is_breakthrough", WW2_LEVELS)
def test_ww2_mapdata_and_push_logic(level_id: str, expect_teams: dict, expect_view: str, is_breakthrough: bool):
    mapdata_path = os.path.join(LEVELS_DIR, level_id, "mapdata.py")
    assert os.path.isfile(mapdata_path), f"Missing {mapdata_path}"
    src = open(mapdata_path, "r").read()
    tree = ast.parse(src, filename=mapdata_path)
    assigned = {t.id for node in tree.body if isinstance(node, ast.Assign) for t in node.targets if isinstance(t, ast.Name)}
    for required in ("kitlimits", "rifleNCO", "gpm_cq", "gpm_coop", "sp1", "sp2", "sp3"):
        assert required in assigned, f"{level_id}/mapdata.py missing `{required}`"

    assert "grad_fuzine" not in src.lower(), f"{level_id}/mapdata.py still references off-map grad_fuzine"
    if is_breakthrough:
        assert "push_chain" in assigned
        assert "attacker=1" in src
        for target_cp in (
            f"CP_64_{level_id}_zadvor",
            f"CP_64_{level_id}_zadvor_bridge",
            f"CP_64_{level_id}_vevce_east",
            f"CP_64_{level_id}_papirnica_vevce",
            f"CP_64_{level_id}_vevce_north",
        ):
            assert f'target="' in src and target_cp in src
        assert "ticketLoss2=9999" in src
    else:
        assert "ticketLoss1=20, ticketLoss2=20" in src


@pytest.mark.parametrize("level_id,expect_teams,expect_view,is_breakthrough", WW2_LEVELS)
def test_ww2_gameplay_statics_pickups_and_sky(level_id: str, expect_teams: dict, expect_view: str, is_breakthrough: bool):
    srv_zip = os.path.join(LEVELS_DIR, level_id, "server.zip")
    with zipfile.ZipFile(srv_zip, "r") as z:
        hp = np.frombuffer(z.read("HeightmapPrimary.raw"), dtype=np.uint16).reshape(1025, 1025) * 0.01
        init_t = z.read("Init.con").decode("latin1")
        tmp_t = z.read("tmp.con").decode("latin1")
        so_t = z.read("StaticObjects.con").decode("latin1")
        gpo_t = z.read("GameModes/gpm_coop/32/GamePlayObjects.con").decode("latin1")
        sky_t = z.read("Sky.con").decode("latin1")
        sa_t = z.read("GameModes/gpm_coop/32/AI/StrategicAreas.ai").decode("latin1")

    assert f"GameLogic.MaximumLevelViewDistance {expect_view}" in init_t
    assert 'gameLogic.setTeamName 1 "YU"' in init_t
    assert "telogrieka" not in init_t.lower(), f"{level_id} still uses Soviet winter telogrieka soldiers"
    kits = re.findall(r'gameLogic\.setKit\s+\d\s+\d\s+"([^"]+)"\s+"([^"]+)"', init_t)
    assert len(kits) == 14
    t1_kits = [k for k, _ in kits[:14:2]]
    assert all(k.startswith("YU_") for k in t1_kits), f"{level_id} Team 1 kits not YU_*: {t1_kits}"

    # Ensure zero stale hardcoded references to slovenia_golovec_v2 or off-map grad_fuzine remain
    assert "grad_fuzine" not in gpo_t.lower(), f"{level_id} GPO still references grad_fuzine"
    assert "grad_fuzine" not in sa_t.lower(), f"{level_id} StrategicAreas still references grad_fuzine"
    with zipfile.ZipFile(srv_zip, "r") as z:
        for name in z.namelist():
            if name.lower().endswith((".con", ".ai", ".cfg", ".tai")):
                txt = z.read(name).decode("latin1", errors="ignore")
                assert "slovenia_golovec_v2" not in txt.lower(), f"{level_id}/{name} still references slovenia_golovec_v2"

    # Verify authentic WWII European FH2 buildings + Zica fortifications, and ZERO modern/fake castle pieces
    statics = set(re.findall(r"Object\.create\s+(\S+)", so_t))
    for req in (
        "fh_eu_bunker1", "bunkerbox", "barbedfence2", "barbedfence3",
        "common_minesignal_german", "hedgehog", "dragonteeth_1a", "sandbg_6m",
        "eu_church1", "horgne_church", "factory_001_cls", "indst_chimney",
        "fh_cablepole_1arm",
    ):
        assert req in statics, f"{level_id} missing `{req}`"
    assert any(s.startswith("village_house_") for s in statics), f"{level_id} missing village_house_* WWII buildings"
    assert any(s.startswith("ru_village_house_") for s in statics), f"{level_id} missing ru_village_house_* WWII buildings"
    assert any(s.startswith("barn_") for s in statics), f"{level_id} missing barn_* WWII buildings"

    forbidden_found = sorted(s for s in statics if s.lower() in WW2_FORBIDDEN_TEMPLATES)
    assert not forbidden_found, f"{level_id} still contains forbidden modern/fake templates: {forbidden_found}"

    # Verify all WWII OSM buildings are grounded on dry terrain and aligned to real OSM footprints
    import math
    import sys
    sys.path.insert(0, os.path.join(WORKSPACE, "scripts"))
    from ww2_osm_buildings import WW2_CATALOG

    osm_pts = _load_osm_building_centers()
    ww2_bldg_count = 0
    osm_dists = []
    for m in re.finditer(
        r"Object\.create\s+(\S+)\s*\r?\nObject\.absolutePosition\s+([-\d.]+)/([-\d.]+)/([-\d.]+)\s*\r?\nObject\.rotation\s+([-\d.]+)",
        so_t,
    ):
        tpl, xs, ys, zs, yaws = m.groups()
        tl = tpl.lower()
        if tl not in WW2_CATALOG:
            continue
        ww2_bldg_count += 1
        spec = WW2_CATALOG[tl]
        ox, oy, oz, yaw = float(xs), float(ys), float(zs), float(yaws)
        rad = math.radians(yaw)
        cx = ox + (spec.ctr_x * math.cos(rad) + spec.ctr_z * math.sin(rad))
        cz = oz + (-spec.ctr_x * math.sin(rad) + spec.ctr_z * math.cos(rad))
        th = _sample_height(hp, cx, cz)
        assert th >= 269.85, f"{level_id} building {tpl} on wet/low ground ({cx:.1f},{cz:.1f}): th={th:.2f}m"
        assert abs(oy - th) <= 2.5, f"{level_id} building {tpl} poorly grounded ({cx:.1f},{cz:.1f}): oy={oy:.2f}, th={th:.2f}"
        d2 = (osm_pts[:, 0] - cx) ** 2 + (osm_pts[:, 1] - cz) ** 2
        d_min = float(math.sqrt(d2.min()))
        osm_dists.append(d_min)
        assert d_min <= 45.0, f"{level_id} building {tpl} at ({cx:.1f},{cz:.1f}) too far from OSM ({d_min:.1f}m)"

    assert ww2_bldg_count >= 700, f"{level_id} expected >= 700 WWII buildings, got {ww2_bldg_count}"
    assert float(np.median(osm_dists)) <= 4.0, f"{level_id} median building-to-OSM dist too high: {np.median(osm_dists):.2f}m"

    # Verify all sandbg_6m sandbags are grounded flush (|y - terr_y| <= 0.35m)
    for m in re.finditer(r"Object\.create\s+sandbg_6m\s*\nObject\.absolutePosition\s+([-\d.]+)/([-\d.]+)/([-\d.]+)", so_t):
        sx, sy, sz = float(m.group(1)), float(m.group(2)), float(m.group(3))
        th = _sample_height(hp, sx, sz)
        assert abs(sy - th) <= 0.35, f"{level_id} floating sandbg_6m at ({sx},{sz}): objY={sy:.2f}, terrY={th:.2f}"

    # Verify pickup crates and loaders
    spawners = set(re.findall(r"ObjectTemplate\.setObjectTemplate\s+\d\s+(\S+)", gpo_t))
    expected_pickups = {
        "BW_PickUpSupportBrenMK2", "BW_PickUpAssaultStenMK2", "BW_PickUpAntitankPiat",
        "RE_PickUpAssaultPPSh41", "RE_PickUpSniper",
        "GW_PickUpAssaultStG44", "GW_PickUpAssaultG43", "GE_PickUpMG42Lafette",
        "GW_PickUpPanzerfaust60m", "GW_PickUpSniperK98Late",
    }
    assert expected_pickups.issubset(spawners), f"Missing pickups: {expected_pickups - spawners}"
    for p in expected_pickups:
        assert p.lower() in tmp_t.lower(), f"Pickup `{p}` not loaded in tmp.con"

    # Verify CP ownership and StrategicAreas alignment
    teams = [int(x) for x in re.findall(r"ObjectTemplate\.team\s+(\d)", gpo_t)]
    dist = {t: teams.count(t) for t in sorted(set(teams))}
    assert dist == expect_teams, f"{level_id} CP teams {dist} != {expect_teams}"
    sa_sides = [int(x) for x in re.findall(r"aiStrategicArea\.setSide\s+(\d)", sa_t)]
    assert sa_sides == teams, f"{level_id} StrategicAreas sides {sa_sides} != CP teams {teams}"

    # Verify dry ground & bounds
    for m in re.finditer(r"Object\.create\s+(\S+)\s*\nObject\.absolutePosition\s+([-\d.]+)/([-\d.]+)/([-\d.]+)", gpo_t):
        name, xs, zs = m.group(1), float(m.group(2)), float(m.group(4))
        assert -950.0 <= xs <= 950.0 and -950.0 <= zs <= 950.0, f"Out of bounds: {name} ({xs},{zs})"
        if "Boat" not in name:
            th = _sample_height(hp, xs, zs)
            assert th >= SEA_WATER_LEVEL + 0.30, f"Underwater object {name}: {th:.2f}m"

    if is_breakthrough:
        assert "30.00/420.00" in sky_t
    else:
        assert "180.00/950.00" in sky_t
    assert r"Skydome.skyTexture objects\textures\sky\slovenia_sky" in sky_t
    assert "Skydome.domeRotation 0" in sky_t


@pytest.mark.parametrize("level_id,expect_teams,expect_view,is_breakthrough", WW2_LEVELS)
def test_ww2_custom_flags_and_info_assets(level_id: str, expect_teams: dict, expect_view: str, is_breakthrough: bool):
    lvl_dir = os.path.join(LEVELS_DIR, level_id)
    desc_path = os.path.join(lvl_dir, "info", f"{level_id}.desc")
    assert "grad fuzine" not in open(desc_path, "r").read().lower(), f"{level_id}.desc still mentions Grad Fuzine"
    tree = ET.parse(desc_path)
    root = tree.getroot()
    name_txt = (root.findtext("name") or "").strip()
    assert re.fullmatch(r"[A-Za-z0-9 -]+", name_txt), f"{level_id}.desc <name> has unsafe chars: {name_txt!r}"
    mode_types = {m.attrib.get("type") for m in root.findall("./modes/mode")}
    for required_mode in ("gpm_cq", "gpm_coop", "sp1", "sp2", "sp3"):
        assert required_mode in mode_types, f"{level_id}.desc missing mode {required_mode}"

    assert os.path.isfile(os.path.join(lvl_dir, "info", "loadmap.png"))
    for mode in ("gpm_cq", "gpm_coop", "sp1"):
        for sz in ("16", "32", "64"):
            assert os.path.isfile(os.path.join(lvl_dir, "info", f"{mode}_{sz}_menumap.png"))

    with zipfile.ZipFile(os.path.join(lvl_dir, "server.zip"), "r") as z:
        for n in z.namelist():
            assert b"slovenia_golovec_v2" not in z.read(n).lower(), f"{level_id}/server.zip stale v2 ref in {n}"

    with zipfile.ZipFile(os.path.join(lvl_dir, "client.zip"), "r") as z:
        cli_names_lower = set()
        for n in z.namelist():
            nl = n.lower().replace("\\", "/")
            cli_names_lower.add(nl)
            assert not nl.endswith(".con"), f"{level_id}/client.zip must not contain server script {n}"
            assert not nl.startswith("gamemodes/"), f"{level_id}/client.zip must not shadow GameModes ({n})"
            assert nl != "tmp.con", f"{level_id}/client.zip must not shadow tmp.con"
            assert b"slovenia_golovec_v2" not in z.read(n).lower(), f"{level_id}/client.zip stale v2 ref in {n}"
        assert "undergrowth.cfg" in cli_names_lower, f"{level_id}/client.zip missing Undergrowth.cfg"

    with zipfile.ZipFile(os.path.join(lvl_dir, "custom_client.zip"), "r") as z:
        for fn in ("staticobjects/common/textures/flag4_c.dds", "staticobjects/common/textures/flag2_c.dds"):
            im = Image.open(io.BytesIO(z.read(fn)))
            assert im.size == (512, 1024)
        # Verify Yugoslav Partisan olive-drab uniform textures (not Soviet yellow-tan khaki)
        u_3p = np.array(Image.open(io.BytesIO(z.read("soldiers/re/textures/ru_late_c.dds"))).convert("RGB"), dtype=np.float32)
        u_1p = np.array(Image.open(io.BytesIO(z.read("soldiers/re/textures/ru_1p_c.dds"))).convert("RGBA"), dtype=np.float32)
        assert u_3p.shape[:2] == (1024, 2048) and u_1p.shape[:2] == (1024, 2048)
        assert u_3p[:, :, 1].mean() >= u_3p[:, :, 0].mean() - 2.0, "3P uniform still yellow-tan instead of olive-drab"
        sky_im = Image.open(io.BytesIO(z.read("textures/sky/slovenia_sky.dds")))
        assert sky_im.size == (2048, 512), f"{level_id} skydome bad size: {sky_im.size}"
    assert os.path.isfile(os.path.join(lvl_dir, "meta.toml")), f"Missing {level_id}/meta.toml"

    with zipfile.ZipFile(os.path.join(lvl_dir, "custom_menu_client.zip"), "r") as z:
        cmenu_names = {n.lower() for n in z.namelist()}
        for fac in ("YU", "RU", "DE"):
            assert Image.open(io.BytesIO(z.read(f"HUD/Texture/Ingame/Flags/Icons/Hud/Score/{fac}/scoreBoard_Flag.dds"))).size == (96, 96)
            assert Image.open(io.BytesIO(z.read(f"HUD/Texture/Ingame/Flags/Icons/Minimap/{fac}/miniMap_CP.dds"))).size == (64, 64)
        assert "nametag/yu/minimap_cp.dds" in cmenu_names
        assert any(n.startswith("hud/texture/ingame/communication/fh2rose/yu/") for n in cmenu_names)


@pytest.mark.skipif(not os.path.isdir(FH2_MOD), reason="FH2 standalone mod not mounted on this host")
@pytest.mark.parametrize("level_id,expect_teams,expect_view,is_breakthrough", WW2_LEVELS)
def test_ww2_live_fh2_archive_templates_and_localization(level_id: str, expect_teams: dict, expect_view: str, is_breakthrough: bool):
    all_tpls = set()
    all_files = set()
    for zp in (
        os.path.join(FH2_MOD, "objects_server.zip"),
        os.path.join(FH2_MOD, "objects_vehicles_server.zip"),
        os.path.join(FH2_MOD, "objects_weapons_server.zip"),
        os.path.join(FH2_MOD, "objects_statics_server.zip"),
        os.path.join(BF2_MOD, "Objects_server.zip"),
    ):
        if not os.path.isfile(zp):
            continue
        with zipfile.ZipFile(zp, "r") as z:
            for n in z.namelist():
                nl = n.lower().replace("\\", "/")
                all_files.add(nl)
                if nl.endswith(".con"):
                    all_tpls.add(os.path.basename(nl)[:-4])
                    if any(nl.startswith(p) for p in ("vehicles/", "weapons/", "soldiers/", "kits/")):
                        txt = z.read(n).decode("latin1", errors="ignore")
                        for m in re.finditer(r"ObjectTemplate\.create\s+(?:PlayerControlObject|DestroyableObject|Kit|Soldier)\s+(\S+)", txt, re.I):
                            all_tpls.add(m.group(1).lower())
                if nl.startswith("kits/") and nl.endswith(".inc"):
                    txt = z.read(n).decode("latin1", errors="ignore")
                    for m in re.finditer(r"ObjectTemplate\.create\s+Kit\s+(\S+)", txt, re.I):
                        all_tpls.add(m.group(1).lower())

    with zipfile.ZipFile(os.path.join(LEVELS_DIR, level_id, "server.zip"), "r") as z:
        srv_files = {n.lower(): n for n in z.namelist()}
        init_t = z.read("Init.con").decode("latin1")
        tmp_t = z.read("tmp.con").decode("latin1")
        so_t = z.read("StaticObjects.con").decode("latin1")
        gpo_t = z.read("GameModes/gpm_coop/32/GamePlayObjects.con").decode("latin1")
        for n in srv_files:
            if n.startswith("kits/yu/") and n.endswith(".inc"):
                txt = z.read(srv_files[n]).decode("latin1", errors="ignore")
                for m in re.finditer(r"ObjectTemplate\.create\s+Kit\s+(\S+)", txt, re.I):
                    all_tpls.add(m.group(1).lower())
        for yu_inc in re.findall(r"run\s+(Kits/YU/\S+\.inc)", tmp_t, re.I):
            assert yu_inc.lower() in srv_files, f"Missing level kit include: {yu_inc}"

    for k, s in re.findall(r'gameLogic\.setKit\s+\d\s+\d\s+"([^"]+)"\s+"([^"]+)"', init_t):
        assert k.lower() in all_tpls and s.lower() in all_tpls
    for inc in re.findall(r"run\s+\.\./\.\./objects/(\S+\.inc)", tmp_t, re.I):
        assert inc.lower() in all_files, f"Missing .inc: {inc}"
    for tpl in set(re.findall(r"Object\.create\s+(\S+)", so_t)):
        assert tpl.lower() in all_tpls, f"Missing static: {tpl}"

    # Verify every static also has a client .staticmesh in FH2/BF2 client archives
    cli_meshes = set()
    for fn in sorted(os.listdir(FH2_MOD)):
        if fn.startswith("objects_statics_client") and fn.endswith(".zip"):
            with zipfile.ZipFile(os.path.join(FH2_MOD, fn), "r") as zc:
                for n in zc.namelist():
                    nl = n.lower().replace("\\", "/")
                    if nl.endswith(".staticmesh"):
                        cli_meshes.add(os.path.basename(nl)[:-11])
    bf2_cli = os.path.join(BF2_MOD, "Objects_client.zip")
    if os.path.isfile(bf2_cli):
        with zipfile.ZipFile(bf2_cli, "r") as zc:
            for n in zc.namelist():
                nl = n.lower().replace("\\", "/")
                if nl.endswith(".staticmesh"):
                    cli_meshes.add(os.path.basename(nl)[:-11])
    for tpl in set(re.findall(r"Object\.create\s+(\S+)", so_t)):
        assert tpl.lower() in cli_meshes, f"Missing client .staticmesh for static: {tpl}"
    for tpl in set(re.findall(r"ObjectTemplate\.setObjectTemplate\s+\d\s+(\S+)", gpo_t)):
        assert tpl.lower() in all_tpls, f"Missing vehicle/pickup: {tpl}"

    utxt_path = os.path.join(FH2_MOD, "localization", "english", f"{level_id}.utxt")
    raw = open(utxt_path, "rb").read()
    assert raw[:2] == b"\xff\xfe"
    utxt_str = raw.decode("utf-16")
    for req_k in (
        f"HUD_LEVELNAME_{level_id}",
        "HUD_TEAMNAME_YU",
        "ARMY_YU",
        "EOR_winningteam_YU",
        "HUD_TEXT_MENU_SPAWN_KIT_YU_RIFLEASSAULT",
        "HUD_TEXT_MENU_SPAWN_KIT_YU_NCO",
        "HUD_TEXT_MENU_SPAWN_KIT_YU_NCO_RIFLE",
    ):
        assert req_k in utxt_str, f"{level_id}.utxt missing {req_k}"
    assert os.path.isfile(os.path.join(FH2_MOD, "levels", level_id, "mapdata.py"))
    assert os.path.isfile(os.path.join(FH2_MOD, "levels", level_id, "meta.toml"))


@pytest.mark.parametrize("level_id,expect_teams,expect_view,is_breakthrough", WW2_LEVELS)
def test_ww2_bridges_drivable_no_holes(level_id: str, expect_teams: dict, expect_view: str, is_breakthrough: bool):
    import math
    import sys
    from collections import Counter

    sys.path.insert(0, os.path.join(WORKSPACE, "scripts"))
    from ww2_engine_roads import WW2_BRIDGES, make_height_sampler

    srv_zip = os.path.join(LEVELS_DIR, level_id, "server.zip")
    with zipfile.ZipFile(srv_zip, "r") as z:
        hp = np.frombuffer(z.read("HeightmapPrimary.raw"), dtype=np.uint16).reshape(1025, 1025) * 0.01
        so_t = z.read("StaticObjects.con").decode("latin1")

    cnt = Counter(re.findall(r"Object\.create\s+(\S+)", so_t))
    assert cnt["ironbridge"] == 1
    assert cnt["woodsteel_bridge_segment"] == 5 and cnt["woodsteel_bridge_head"] == 2
    assert cnt["lrg_stonebridge"] == 3 and cnt["lrg_stonebridge_head"] == 2

    sh = make_height_sampler(hp)
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        for sign in (-1.0, 1.0):
            # Abutment lip must sit flush with bridge deck (no hole, no step!)
            for d in (0.0, 1.0, 2.0, 3.0, 4.0):
                h = sh(b.cx + sign * (b.deck_half + d) * ux, b.cz + sign * (b.deck_half + d) * uz)
                assert h >= SEA_WATER_LEVEL + 2.0, f"{level_id} hole at {b.name} d={sign*(b.deck_half+d):.1f}: h={h:.2f}"
                assert abs(h - b.y_road) <= 0.30, f"{level_id} lip step at {b.name} d={sign*(b.deck_half+d):.1f}: h={h:.2f} vs {b.y_road:.2f}"
            # Approach ramp must have smooth drivable grade (<= 0.25 slope, < 14 deg)
            prev_h = sh(b.cx + sign * b.deck_half * ux, b.cz + sign * b.deck_half * uz)
            for d in range(1, 21):
                cur_h = sh(b.cx + sign * (b.deck_half + d) * ux, b.cz + sign * (b.deck_half + d) * uz)
                assert abs(cur_h - prev_h) <= 0.25, f"{level_id} steep ramp at {b.name} d={sign*(b.deck_half+d):.1f}: {prev_h:.2f}->{cur_h:.2f}"
                prev_h = cur_h


@pytest.mark.parametrize("level_id,expect_teams,expect_view,is_breakthrough", WW2_LEVELS)
def test_ww2_compiled_engine_roads(level_id: str, expect_teams: dict, expect_view: str, is_breakthrough: bool):
    srv_zip = os.path.join(LEVELS_DIR, level_id, "server.zip")
    cli_zip = os.path.join(LEVELS_DIR, level_id, "client.zip")

    with zipfile.ZipFile(srv_zip, "r") as zs:
        cr = zs.read("CompiledRoads.con").decode("latin1")
    tpls = re.findall(r"^object\.create\s+(\S+)", cr, re.M)
    meshes_ref = re.findall(r"^object\.geometry\.loadMesh\s+(\S+)", cr, re.M)
    assert len(tpls) >= 80 and len(tpls) == len(meshes_ref), f"{level_id} too few CompiledRoads entries: {len(tpls)}"

    allowed_tpls = {
        "tramway", "lebisey_mainroad", "zuydcoot_paved", "zuydcoot_smallpaved",
        "Ihantala_countryroad", "Bessin_DirtRoad", "phl_small_path", "Ihantala_path",
    }
    assert set(tpls).issubset(allowed_tpls), f"Unexpected road templates: {set(tpls) - allowed_tpls}"
    assert "lebisey_mainroad" in tpls and "zuydcoot_paved" in tpls and "Ihantala_countryroad" in tpls
    assert tpls.count("tramway") >= 4, f"{level_id} missing Papirnica Vevce OSM railway spur: {tpls.count('tramway')}"
    assert tpls.count("phl_small_path") >= 30, f"{level_id} missing forest tracks: {tpls.count('phl_small_path')}"
    assert tpls.count("Ihantala_path") >= 10, f"{level_id} missing forest paths: {tpls.count('Ihantala_path')}"

    if os.path.isdir(FH2_MOD):
        with zipfile.ZipFile(os.path.join(FH2_MOD, "objects_server.zip"), "r") as zos:
            road_cons = {os.path.basename(n).lower() for n in zos.namelist() if n.lower().startswith("roads/") and n.lower().endswith("_compiled.con")}
        for rt in set(tpls):
            assert f"{rt.lower()}_compiled.con" in road_cons, f"Missing FH2 road template {rt}_compiled.con"

    with zipfile.ZipFile(cli_zip, "r") as zc:
        cli_map = {n.lower().replace("\\", "/"): n for n in zc.namelist()}
        for mref in meshes_ref:
            assert mref.lower().startswith(f"levels\\{level_id}\\roads\\"), f"Bad road mesh path: {mref}"
            rel = "roads/" + os.path.basename(mref.replace("\\", "/")).lower()
            assert rel in cli_map, f"{level_id}/client.zip missing {rel}"
            raw = zc.read(cli_map[rel])
            ver = struct.unpack_from("<I", raw, 0)[0]
            assert ver == 0x00010004, f"{rel} bad version 0x{ver:x}"
            nv = struct.unpack_from("<I", raw, 48)[0]
            ni = struct.unpack_from("<I", raw, 52 + nv * 32)[0]
            nc = struct.unpack_from("<I", raw, 52 + nv * 32 + 4 + ni * 2)[0]
            assert len(raw) == 52 + nv * 32 + 4 + ni * 2 + 4 + nc * 24, f"{rel} size mismatch"
            assert ni % 3 == 0 and nv > 0 and nc > 0
            va = np.frombuffer(raw, dtype=np.float32, count=nv * 8, offset=52).reshape(nv, 8)
            assert np.isfinite(va).all(), f"{rel} contains NaN/Inf verts"
            idxs = np.frombuffer(raw, dtype=np.uint16, count=ni, offset=52 + nv * 32 + 4)
            assert int(idxs.max()) < nv, f"{rel} index out of bounds"
            # Check upward +Y winding on all triangles
            tris = idxs.reshape(-1, 3)
            p0, p1, p2 = va[tris[:, 0], :3], va[tris[:, 1], :3], va[tris[:, 2], :3]
            ny = (p1[:, 2] - p0[:, 2]) * (p2[:, 0] - p0[:, 0]) - (p1[:, 0] - p0[:, 0]) * (p2[:, 2] - p0[:, 2])
            assert (ny >= -1e-6).all(), f"{rel} has downward-facing road triangles"
            # Check chunk index counts sum exactly to ni
            tr_off = 52 + nv * 32 + 4 + ni * 2 + 4
            chk_sum = sum(struct.unpack_from("<I", raw, tr_off + k * 24 + 4)[0] for k in range(nc))
            assert chk_sum == ni, f"{rel} chunk sum {chk_sum} != {ni}"


@pytest.mark.parametrize("level_id,expect_teams,expect_view,is_breakthrough", WW2_LEVELS)
def test_ww2_no_yellow_centerlines_and_terraindata_synced(level_id: str, expect_teams: dict, expect_view: str, is_breakthrough: bool):
    import sys

    sys.path.insert(0, os.path.join(WORKSPACE, "scripts"))
    from ww2_engine_roads import WW2_BRIDGES

    cli_zip = os.path.join(LEVELS_DIR, level_id, "client.zip")
    srv_zip = os.path.join(LEVELS_DIR, level_id, "server.zip")
    with zipfile.ZipFile(srv_zip, "r") as zs:
        hp = np.frombuffer(zs.read("HeightmapPrimary.raw"), dtype=np.uint16).reshape(1025, 1025) * 0.01

    with zipfile.ZipFile(cli_zip, "r") as zc:
        # Check colormap tiles for zero bright yellow street centerlines
        for iz in (0, 2, 4, 6):
            for ix in (1, 3, 5):
                arr = np.array(Image.open(io.BytesIO(zc.read(f"Colormaps/tx{ix:02d}x{iz:02d}.dds"))).convert("RGB"))
                yellow = (arr[:, :, 0] > 210) & (arr[:, :, 1] > 200) & (arr[:, :, 2] < 175)
                assert int(yellow.sum()) == 0, f"{level_id} painted yellow centerline pixels in tx{ix:02d}x{iz:02d}.dds: {yellow.sum()}"

        # Verify terraindata.raw patch vertices match HeightmapPrimary.raw at all 3 bridge abutments
        td = zc.read("terraindata.raw")
        shift = 24 + 4 * (len(level_id) - len("slovenia_golovec_v2"))
        pos = 782593 + shift
        td_h = np.zeros((1025, 1025), dtype=np.float32)
        for _ in range(64):
            px, pz = struct.unpack_from("<ii", td, pos)
            ix, iz = px + 4, pz + 4
            pos += 32
            vbuf = np.frombuffer(td, dtype=np.uint8, count=16641 * 24, offset=pos).reshape(129, 129, 24)
            td_h[iz * 128 : iz * 128 + 129, ix * 128 : ix * 128 + 129] = (
                vbuf[:, :, 4:8].copy().view(np.float32).reshape(129, 129) * 0.01
            )
            pos += 16641 * 24
            while True:
                marker = struct.unpack_from("<i", td, pos)[0]
                pos += 4
                if marker == -1:
                    break
                _, _, _, _, _, c1, _, _, c3 = struct.unpack_from("<iffffii4si", td, pos)
                pos += 36 + (c1 + c3 * 12) * 2
        assert float(np.abs(td_h - hp).max()) <= 0.02, f"{level_id} terraindata.raw out of sync with HeightmapPrimary.raw"
        # Spot check bridge abutment coords explicitly
        for b in WW2_BRIDGES:
            c = int(round((b.cx + 1024.0) / 2.0))
            r = int(round((b.cz + 1024.0) / 2.0))
            assert abs(float(td_h[r, c] - hp[r, c])) <= 0.02


@pytest.mark.parametrize("level_id,expect_teams,expect_view,is_breakthrough", WW2_LEVELS)
def test_ww2_vegetation_clear_immersion_props_and_ambient(level_id: str, expect_teams: dict, expect_view: str, is_breakthrough: bool):
    import math
    import sys

    sys.path.insert(0, os.path.join(WORKSPACE, "scripts"))
    from ww2_osm_buildings import WW2_CATALOG
    from ww2_engine_roads import WW2_BRIDGES, extract_ww2_road_network

    srv_zip = os.path.join(LEVELS_DIR, level_id, "server.zip")
    cli_zip = os.path.join(LEVELS_DIR, level_id, "client.zip")

    with zipfile.ZipFile(srv_zip, "r") as zs:
        hp = np.frombuffer(zs.read("HeightmapPrimary.raw"), dtype=np.uint16).reshape(1025, 1025) * 0.01
        og = np.frombuffer(zs.read("Overgrowth/Overgrowth.raw"), dtype=np.uint8).reshape(1025, 1025)
        so = zs.read("StaticObjects.con").decode("latin1")
        amb = zs.read("AmbientObjects.con").decode("latin1")
    with zipfile.ZipFile(cli_zip, "r") as zc:
        ug = np.frombuffer(zc.read("Undergrowth.raw"), dtype=np.uint8).reshape(1025, 1025)

    # 1. Zero visual Overgrowth trees or Undergrowth grass at WWII building centers
    for m in re.finditer(
        r"Object\.create\s+(\S+)\s*\r?\nObject\.absolutePosition\s+([-\d.]+)/([-\d.]+)/([-\d.]+)\s*\r?\nObject\.rotation\s+([-\d.]+)",
        so,
    ):
        tpl, xs, ys, zs_, yaws = m.groups()
        tl = tpl.lower()
        if tl not in WW2_CATALOG:
            continue
        spec = WW2_CATALOG[tl]
        rad = math.radians(float(yaws))
        cx = float(xs) + (spec.ctr_x * math.cos(rad) + spec.ctr_z * math.sin(rad))
        cz = float(zs_) + (-spec.ctr_x * math.sin(rad) + spec.ctr_z * math.cos(rad))
        c = int(np.clip(round((cx + 1024.0) * 0.5), 0, 1024))
        r = int(np.clip(round((cz + 1024.0) * 0.5), 0, 1024))
        assert og[r, c] == 0, f"{level_id} visual Overgrowth tree inside {tpl} at ({cx:.1f},{cz:.1f})"
        assert ug[r, c] == 15, f"{level_id} visual Undergrowth grass inside {tpl} at ({cx:.1f},{cz:.1f})"

    # 2. Zero visual Overgrowth/Undergrowth along all 3 bridge spans & approaches
    for b in WW2_BRIDGES:
        rad = math.radians(b.yaw_deg)
        ux, uz = math.sin(rad), math.cos(rad)
        for d in range(-38, 39, 2):
            c = int(np.clip(round((b.cx + d * ux + 1024.0) * 0.5), 0, 1024))
            r = int(np.clip(round((b.cz + d * uz + 1024.0) * 0.5), 0, 1024))
            assert og[r, c] == 0, f"{level_id} visual Overgrowth tree on {b.name} d={d}"
            assert ug[r, c] == 15, f"{level_id} visual Undergrowth grass on {b.name} d={d}"

    # 3. Zero visual Overgrowth/Undergrowth at compiled road/trail vertices
    roads, _ = extract_ww2_road_network(os.path.join(WORKSPACE, ".osm_cache"), hp, max_splines=450)
    for surf, pts, _ in roads:
        for x, z in pts:
            c = int(np.clip(round((x + 1024.0) * 0.5), 0, 1024))
            r = int(np.clip(round((z + 1024.0) * 0.5), 0, 1024))
            assert og[r, c] == 0, f"{level_id} visual Overgrowth on {surf} at ({x:.1f},{z:.1f})"
            assert ug[r, c] == 15, f"{level_id} visual Undergrowth on {surf} at ({x:.1f},{z:.1f})"

    # 4. Authentic May 1945 immersion props present
    statics = set(re.findall(r"Object\.create\s+(\S+)", so))
    for req in (
        "drg_gw_o_halle1_static", "cemetry_gravestones_1", "cemetry_cross",
        "catholic_cross", "alliedtent", "fh_crossing_sign",
    ):
        assert req in statics, f"{level_id} missing immersion prop `{req}`"

    # 4b. Rural village-yard farm props (many!) + garden fences
    from collections import Counter as _C
    cnt = _C(re.findall(r"Object\.create\s+(\S+)", so))
    yard_tpls = ("firewood", "barrel_green", "bicycle", "common_2wheelscart1", "haystack_small1",
                 "hayrack", "haystack", "bulge_haystack", "common_donkey_cart")
    assert sum(cnt[t] for t in yard_tpls) >= 100, f"{level_id} too few village-yard farm props"
    assert cnt["france_gardenfence_10m"] >= 20, f"{level_id} too few garden fences"
    assert sum(cnt[t] for t in ("haystack", "haystack_small1", "bulge_haystack")) >= 10

    # 4c. Zica barbed wire: contiguous panels laid end-to-end along the belt (no stray/misoriented pieces)
    wires = []
    for m in re.finditer(
        r"Object\.create\s+barbedfence2\s*\r?\nObject\.absolutePosition\s+([-\d.]+)/([-\d.]+)/([-\d.]+)\s*\r?\nObject\.rotation\s+([-\d.]+)", so):
        wires.append((float(m.group(1)), float(m.group(3)), math.radians(float(m.group(4)))))
    assert len(wires) >= 60, f"{level_id} too few barbedfence2 panels: {len(wires)}"
    for wx, wz, wy in wires:
        ax, az = math.cos(wy), -math.sin(wy)  # panel long axis (local +X)
        ok = False
        for ox, oz, _ in wires:
            if (ox, oz) == (wx, wz):
                continue
            dx, dz = ox - wx, oz - wz
            along = dx * ax + dz * az
            lat = -dx * az + dz * ax
            if abs(along) <= 10.5 and abs(lat) <= 4.5 and abs(along) >= 5.0:
                ok = True
                break
        assert ok, f"{level_id} isolated/misoriented barbedfence2 panel at ({wx:.1f},{wz:.1f})"

    # 5. Clean AmbientObjects.con (no fake MHE Fuzine weir/generator sounds)
    amb_low = amb.lower()
    for bad in ("weir_dam", "weir_gen", "fuzine"):
        assert bad not in amb_low, f"{level_id} AmbientObjects.con still contains `{bad}`"
    for good in ("s_vevce_papermill", "s_forest_svurh", "s_town_vevce", "s_river_bridge_mill"):
        assert good in amb_low, f"{level_id} AmbientObjects.con missing `{good}`"

    # 6. Verify OvergrowthCollision trees are properly raised above terrain (not half-buried at y_min)
    with zipfile.ZipFile(srv_zip, "r") as zs:
        ogc = zs.read("Overgrowth/OvergrowthCollision.con").decode("latin1")
    pine_diffs = []
    for m in re.finditer(
        r"Object\.create\s+nc_pinebig01\s*\r?\nObject\.absoluteTransformation\s+\[[^\]]+\]\[[^\]]+\]\[[^\]]+\]\[([-\d.]+)/([-\d.]+)/([-\d.]+)/1\]",
        ogc,
    ):
        tx, ty, tz = float(m.group(1)), float(m.group(2)), float(m.group(3))
        pine_diffs.append(ty - _sample_height(hp, tx, tz))
    assert pine_diffs and float(np.median(pine_diffs)) >= 4.5, f"{level_id} nc_pinebig01 half-buried: {np.median(pine_diffs):.2f}m"
