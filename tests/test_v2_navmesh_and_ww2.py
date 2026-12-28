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
        assert vu0 >= 1 and vu1 == 3, f"{level_id} Vehicle.qtr invalid header ({vu0}, {vu1})"
        vc0, vc1 = struct.unpack_from("<II", veh_clb, 0)
        assert vc0 == 5 and vc1 >= 1, f"{level_id} Vehicle.clb invalid header ({vc0}, {vc1})"

        cell_m, nx, ny = struct.unpack_from("<fII", ahm, 0)
        assert cell_m == 16.0 and nx == 128 and ny == 128
        assert len(ahm) == 20 + 128 * 128 * 2

        assert "ai/ai.ai" in names_lower
        ai_txt = z.read(names_lower["ai/ai.ai"]).decode("latin1")
        assert "ai.init 2" in ai_txt

        for mode in ("gpm_coop", "sp1"):
            for sz in ("16", "32", "64"):
                sa_key = f"gamemodes/{mode}/{sz}/ai/strategicareas.ai"
                assert sa_key in names_lower, f"{level_id} missing {sa_key}"
                sa_txt = z.read(names_lower[sa_key]).decode("latin1")
                assert "aiStrategicArea.createFromControlPoint" in sa_txt
                assert "aiStrategicArea.addWayPoint" in sa_txt


@pytest.mark.parametrize("level_id,expect_teams,expect_view,is_breakthrough", WW2_LEVELS)
def test_ww2_mapdata_and_push_logic(level_id: str, expect_teams: dict, expect_view: str, is_breakthrough: bool):
    mapdata_path = os.path.join(LEVELS_DIR, level_id, "mapdata.py")
    assert os.path.isfile(mapdata_path), f"Missing {mapdata_path}"
    src = open(mapdata_path, "r").read()
    tree = ast.parse(src, filename=mapdata_path)
    assigned = {t.id for node in tree.body if isinstance(node, ast.Assign) for t in node.targets if isinstance(t, ast.Name)}
    for required in ("kitlimits", "rifleNCO", "gpm_cq", "gpm_coop", "sp1", "sp2", "sp3"):
        assert required in assigned, f"{level_id}/mapdata.py missing `{required}`"

    if is_breakthrough:
        assert "push_chain" in assigned
        assert "attacker=1" in src
        for target_cp in (
            f"CP_64_{level_id}_zadvor",
            f"CP_64_{level_id}_zadvor_bridge",
            f"CP_64_{level_id}_vevce_mill",
            f"CP_64_{level_id}_grad_fuzine",
            f"CP_64_{level_id}_axis_hq",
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
        gpo_t = z.read("GameplayObjects.con").decode("latin1")
        sky_t = z.read("Sky.con").decode("latin1")
        sa_t = z.read("AI/StrategicAreas.ai").decode("latin1")

    assert f"GameLogic.MaximumLevelViewDistance {expect_view}" in init_t
    kits = re.findall(r'gameLogic\.setKit\s+\d\s+\d\s+"([^"]+)"\s+"([^"]+)"', init_t)
    assert len(kits) == 14

    # Ensure zero stale hardcoded references to slovenia_golovec_v2 remain in any text config
    with zipfile.ZipFile(srv_zip, "r") as z:
        for name in z.namelist():
            if name.lower().endswith((".con", ".ai", ".cfg", ".tai")):
                txt = z.read(name).decode("latin1", errors="ignore")
                assert "slovenia_golovec_v2" not in txt.lower(), f"{level_id}/{name} still references slovenia_golovec_v2"

    # Verify Zica fortifications and authentic Grad Fuzine castle complex (no oversized dam truss)
    statics = set(re.findall(r"Object\.create\s+(\S+)", so_t))
    for req in (
        "fh_eu_bunker1", "bunkerbox", "barbedfence2", "barbedfence3",
        "common_minesignal_german", "hedgehog", "dragonteeth_1a", "sandbg_6m",
        "chateaux", "crete_castle_tower1", "crete_castle_tower2", "crete_castle_10m_gate",
    ):
        assert req in statics, f"{level_id} missing `{req}`"
    assert "dam_ironbridge_part2" not in statics, f"{level_id} still contains oversized dam_ironbridge_part2"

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


@pytest.mark.parametrize("level_id,expect_teams,expect_view,is_breakthrough", WW2_LEVELS)
def test_ww2_custom_flags_and_info_assets(level_id: str, expect_teams: dict, expect_view: str, is_breakthrough: bool):
    lvl_dir = os.path.join(LEVELS_DIR, level_id)
    desc_path = os.path.join(lvl_dir, "info", f"{level_id}.desc")
    ET.parse(desc_path)

    assert os.path.isfile(os.path.join(lvl_dir, "info", "loadmap.png"))
    for mode in ("gpm_cq", "gpm_coop", "sp1"):
        for sz in ("16", "32", "64"):
            assert os.path.isfile(os.path.join(lvl_dir, "info", f"{mode}_{sz}_menumap.png"))

    with zipfile.ZipFile(os.path.join(lvl_dir, "custom_client.zip"), "r") as z:
        for fn in ("staticobjects/common/textures/flag4_c.dds", "staticobjects/common/textures/flag2_c.dds"):
            im = Image.open(io.BytesIO(z.read(fn)))
            assert im.size == (512, 1024)

    with zipfile.ZipFile(os.path.join(lvl_dir, "custom_menu_client.zip"), "r") as z:
        for fac in ("RU", "DE"):
            assert Image.open(io.BytesIO(z.read(f"HUD/Texture/Ingame/Flags/Icons/Hud/Score/{fac}/scoreBoard_Flag.dds"))).size == (96, 96)
            assert Image.open(io.BytesIO(z.read(f"HUD/Texture/Ingame/Flags/Icons/Minimap/{fac}/miniMap_CP.dds"))).size == (64, 64)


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
        init_t = z.read("Init.con").decode("latin1")
        tmp_t = z.read("tmp.con").decode("latin1")
        so_t = z.read("StaticObjects.con").decode("latin1")
        gpo_t = z.read("GameplayObjects.con").decode("latin1")

    for k, s in re.findall(r'gameLogic\.setKit\s+\d\s+\d\s+"([^"]+)"\s+"([^"]+)"', init_t):
        assert k.lower() in all_tpls and s.lower() in all_tpls
    for inc in re.findall(r"run\s+\.\./\.\./objects/(\S+\.inc)", tmp_t, re.I):
        assert inc.lower() in all_files, f"Missing .inc: {inc}"
    for tpl in set(re.findall(r"Object\.create\s+(\S+)", so_t)):
        assert tpl.lower() in all_tpls, f"Missing static: {tpl}"
    for tpl in set(re.findall(r"ObjectTemplate\.setObjectTemplate\s+\d\s+(\S+)", gpo_t)):
        assert tpl.lower() in all_tpls, f"Missing vehicle/pickup: {tpl}"

    utxt_path = os.path.join(FH2_MOD, "localization", "english", f"{level_id}.utxt")
    raw = open(utxt_path, "rb").read()
    assert raw[:2] == b"\xff\xfe"
    assert f"HUD_LEVELNAME_{level_id}" in raw.decode("utf-16")
    assert os.path.isfile(os.path.join(FH2_MOD, "levels", level_id, "mapdata.py"))
