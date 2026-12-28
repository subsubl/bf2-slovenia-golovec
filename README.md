# Battlefield 2 — Slovenia Golovec (`slovenia_golovec`)

[![Build & Verification Status](https://img.shields.io/badge/pytest-244%20passed-brightgreen.svg)](tests/)
[![Battlefield 2](https://img.shields.io/badge/Engine-Refractor%202-blue.svg)](https://en.wikipedia.org/wiki/Refractor_2)
[![License](https://img.shields.io/badge/License-MIT%20%2F%20CC--BY-orange.svg)](#license)
[![GitHub Repo](https://img.shields.io/badge/GitHub-subsubl%2Fbf2--slovenia--golovec-lightgrey.svg)](https://github.com/subsubl/bf2-slovenia-golovec)

An authentic, 1:1 real-world **Battlefield 2** multiplayer level recreating Southeast Ljubljana, the Golovec forested mountain ridge, and the Ljubljanica river valley in Slovenia ($46.046559^\circ\text{ N}, 14.592945^\circ\text{ E}$).

Built with precision geospatial workflows combining **Slovenian Ministry of the Environment & GURS 1 m airborne LiDAR (DMR/D48/GK)**, **GURS normalized Digital Surface Models (nDMP)**, **Ministry of Agriculture land-use polygons (RABA-KGZ)**, and **OpenStreetMap vector geodata**.

Designed for **maximum immersion and authentic physics** while remaining **100% vanilla BF2 compatible and ultra-fast on vintage / budget hardware** (zero custom textures or GPU-crushing shaders required).

---

## 📸 Screenshots & Visual Showcase

### Real DirectX 9 Engine Renders (Refractor 2 / `BF2Editor.exe`)

| Full 2 km × 2 km Map (1:1 Scale) | Fužine & Vevče River Bend | Zadvor & South River Bend |
| :---: | :---: | :---: |
| ![DX9 Engine Top-Down Full Map](docs/screenshots/engine_topdown.png) | ![DX9 Engine Fužine & Vevče Bridges](docs/screenshots/engine_bridges.png) | ![DX9 Engine Zadvor Bend](docs/screenshots/engine_zadvor.png) |

### WWII May 1945 Ljubljana — Forgotten Hope 2 Editions

| Pre-Dawn Breakthrough (`slovenia_golovec_ww2`) | Daylight Conquest (`slovenia_golovec_ww2_day`) |
| :---: | :---: |
| ![WWII Pre-Dawn Breakthrough Loadscreen](docs/screenshots/ww2_predawn_loadmap.png) | ![WWII Daylight Conquest Loadscreen](docs/screenshots/ww2_daylight_loadmap.png) |

| *Žica* Fortifications, 3 Bridges & Unified Bot Navmesh | Custom Per-Level WWII Flags (3D Cloth + HUD) |
| :---: | :---: |
| ![May 1945 Zica Fortifications and Navmesh Overview](docs/screenshots/ww2_zica_navmesh_overview.png) | ![Custom Partisan and Wehrmacht Balkenkreuz Flags](docs/screenshots/ww2_faction_flags.png) |

---

## 🗺️ Map Overview

![Slovenia Golovec Map Overview](ColorMap_preview.png)

- **Combat Area:** $2048 \times 2048\text{ m}$ (4.19 km²) spanning Golovec Ridge, Litijska Valley, Štepanjsko naselje, Fužine Castle, and Vevče/Kašelj.
- **Elevation Range:** $266.75\text{ m}$ (Ljubljanica riverbed) to $451.32\text{ m}$ (Golovec summit).
- **Supported Gamemodes:** Conquest Head-On (16, 32, 64 players) with tanks, APCs, and transport jeeps.
- **Armies:** China (CH) vs. United States (US) / European forces.

---

## 🌟 Key Features

### 1. 1:1 Slovenian Airborne LiDAR Elevation & LOD System
- Exact GURS DMR terrain elevation compiled directly into **Refractor 2's native binary `terraindata.raw`** (46.4 MB).
- **Quadtree Frustum Bounding Boxes:** All 5,461 quadtree nodes mathematically computed from LiDAR minima/maxima to guarantee zero ground clipping or LOD pop-in at any viewing distance.
- Smoothly graded 5-meter foundation pads under hillside buildings so doorways sit flush without buried entrances or floating corners.

### 2. Ljubljanica River & 5 Authentic Bridge Crossings
- **Hydrodynamic Bathymetry:** Carved a 2.75 m deep channel strictly inside the OSM river boundary, normalized to `setSeaWaterLevel 269.50` so 100% of the Ljubljanica is navigable from West to East with zero flooding of Eastern agricultural fields.
- **5 Real-World Bridges:**
  1. **A1 Motorway Bridge** (`highway_bridge_low` multi-span)
  2. **Fužine Castle Bridge** (`lrg_stonebridge`)
  3. **Vevče Bridge** (`woodsteel_bridge` 3-segment)
  4. **Zadvor / Vevče South Bend Bridge** (`lrg_stonebridge`)
  5. **Kašelj / Zalog Bridge** (`woodsteel_bridge` 3-segment)
- Complete with graded approach embankments and seamless road-deck transitions.

### 3. OpenStreetMap & RABA-KGZ Detailmaps & Ground Physics
- **Multi-Material Blending:** Baked asphalt roads (`motorway`, `secondary`, `tertiary`), gravel trails, steep Golovec limestone crags, and agricultural fields into 64 DXT1 terrain detailmaps (`Detailmaps/tx*_1.dds` & `LowDetailmaps/tx*.dds`).
- **Vehicle & Footstep Physics (`HeightmapPrimary.mat`):** Realistic surface friction and dust/splash audio effects when driving or sprinting across tarmac, dirt, grass, gravel, or water.

### 4. GURS nDMP Canopy & 3-Zone Forest Overgrowth
- Tree and bush canopies classified directly from the GURS LiDAR normalized canopy model (`Overgrowth.raw`):
  - **Zone 1 (Scrub / Bushes 1.5–4.5 m):** Hedgerows and field margins (`nc_medbush01`, `nc_leafybush01`).
  - **Zone 2 (Woods Edge 4.5–11.5 m):** Mixed riparian birch and oak along the Ljubljanica riverbanks.
  - **Zone 3 (Forest Interior >= 11.5 m):** Dense mature Golovec pine, beech, and oak forest.
- **9,114 Solid LiDAR Tree Trunks (`OvergrowthCollision.con`):** Full soldier and vehicle collision cover across all 256 map patches.
- **Shoreline Cattails & Reeds (`Undergrowth.raw`):** Lush reeds and riverbanks within 3.5 m of the water.

### 5. Curated Slovenian Landmarks & Infrastructure
- **MHE Fužine Hydroelectric Dam & Weir:** Powerhouse station and weir overflow crest.
- **Grad Fužine (Fužine Castle):** Stone perimeter courtyard walls overlooking the river bend.
- **Golovec Ridge Radio Towers & Antennas:** High-altitude communication masts on the crest.
- **Vevče Paper Mill:** Industrial smokestack, silos, and factory warehouses.
- **Power Grid & Road Lighting:** High-voltage transmission towers, utility poles, and street lighting along the A1 corridor.

### 6. 3D Positional Spatial Audio & Interactive Wildlife
- **Positional Soundscapes (`AmbientObjects.con`):** Rushing weir rapids at MHE Fužine, turbine hum, continuous water lapping under all 5 bridges, ridge wind on Golovec, and village ambience.
- **Dynamic Forest Bird Flocks:** 10 interactive bird triggers (`Trigger_birds*`) that startle and scatter into the air when players sprint through forest clearings or riverbanks.

### 7. Strategic 6-Flag Landmark Conquest Layout
- Expanded combat boundary ($-950\text{ m}$ to $+950\text{ m}$) ensuring all 5 river crossings are in play:
  - **🚩 CP 1: `CP_EU_BASE`** (Golovec Ridge South Base) — Tanks, APCs, Fast Attack Jeeps
  - **🚩 CP 2: `CP_GOLOVEC_PASS`** (Hrušica / Litijska Cesta Pass) — APCs, Jeeps
  - **🚩 CP 3: `CP_STEPANJSKO_A1`** (Štepanjsko & A1 Motorway Bridge) — Tanks, Jeeps
  - **🚩 CP 4: `CP_GRAD_FUZINE`** (Fužine Castle & Weir Crossing) — APCs, Jeeps
  - **🚩 CP 5: `CP_ZADVOR_SOUTH_BEND`** (Zadvor / South River Bend) — APCs, Jeeps
  - **🚩 CP 6: `CP_MEC_BASE`** (Vevče / Kašelj North Bank Base) — Tanks, APCs, Jeeps

---

## 📂 Repository Structure

```text
├── levels/
│   ├── slovenia_golovec/           # V1: 4 km (1:2 scale) full-ridge level
│   │   ├── client.zip
│   │   ├── server.zip
│   │   └── Info/
│   └── slovenia_golovec_v2/        # V2: 2 km (true 1:1 scale) river-centred level
│       ├── client.zip              # PR-style GIS colormap, 64x2 6-layer detailmaps, minimap
│       ├── server.zip              # Native 2 m LiDAR DEM, 1:1 roads & 3 bridges, 6 CPs
│       └── Info/
├── scripts/
│   ├── compile_slovenia_golovec.py    # V1 automated compilation pipeline
│   ├── compile_slovenia_golovec_v2.py # V2 (1:1 scale) compilation pipeline
│   ├── build_slovenia_golovec_ww2.py  # WWII May 1945 FH2 level builder (Pre-Dawn & Daylight)
│   ├── ww2_osm_buildings.py           # Real OSM + 0.5m GURS nDMP WWII European building generator
│   ├── ww2_engine_roads.py            # Full-span bridges + Refractor 2 compiled road/trail/rail meshes
│   └── ww2_terrain_patch.py           # Clean 1945 colormaps, veg clearing, terraindata sync & lightmap bake
├── docs/
│   ├── PROJECT_REALITY_MAPPING_GUIDE.md  # PR mapping standards & reference specs
│   └── project_reality/                  # PR official documentation pages
├── tests/                          # 225 pytest verification suites
├── Heightmap.raw                   # Full-resolution 2049x2049 16-bit LiDAR DEM
└── ColorMap_preview.png            # 4096x4096 aerial orthophoto
```

---

## 🚀 Installation & Play

1. **Locate your Battlefield 2 Levels Directory:**
   - **Local Install:** `/media/ator/Tera/Bf2/Battlefield 2/mods/bf2/Levels/`
   - **Linux / Wine:** `~/.wine/drive_c/Program Files (x86)/EA Games/Battlefield 2/mods/bf2/Levels/`
   - **Windows:** `C:\Program Files (x86)\EA Games\Battlefield 2\mods\bf2\Levels\`

2. **Copy the Level Folder(s):**
   ```bash
   BF2_LEVELS="/media/ator/Tera/Bf2/Battlefield 2/mods/bf2/Levels"
   mkdir -p "$BF2_LEVELS/slovenia_golovec_v2" "$BF2_LEVELS/slovenia_golovec"
   cp -r levels/slovenia_golovec_v2/{client.zip,server.zip,Info} "$BF2_LEVELS/slovenia_golovec_v2/"
   cp -r levels/slovenia_golovec/{client.zip,server.zip,Info} "$BF2_LEVELS/slovenia_golovec/"
   ```

3. **Clear the Shader Cache (Recommended after updates):**
   - Delete all files inside `Documents/Battlefield 2/mods/bf2/cache/`.

4. **Launch the Game:**
   - Select **Multiplayer** (Create Local) or **Singleplayer**, choose **Slovenia Golovec V2 (1:1 2km)** (or **Slovenia Golovec (4km)**), and deploy!

---

## 🛠️ Automated Compilation & Testing

To recompile the maps from source geodata (automatically builds and installs into `/media/ator/Tera/Bf2/Battlefield 2/mods/bf2/Levels/`):
```bash
python3 scripts/compile_slovenia_golovec_v2.py
python3 scripts/compile_slovenia_golovec.py
```

To run the automated test suite (verifying terrain headers, quadtree geometry, normals, and `.con` syntax):
```bash
pytest -v
```

---

## 🤖 Binary Bot Navmesh (`slovenia_golovec_v2` & `slovenia_golovec_ww2*`)

All 1:1 2 km levels ship with **compiled official BF2 Editor binary bot navmeshes** (`.qtr`, `.clb`, `.ahm`) generated from `scripts/export_v2_navmesh_obj.py` -> `NavMesh.exe` -> `BF2Editor.exe +runConFileAndClose "saveQuadNoP4"`:

- **Unified Single-Island Topology:** All 3 Ljubljanica bridge decks (`Papirnica Vevče Mill Bridge`, `Vevče Main Bridge`, `Zadvor South Crossing`) are vertex-welded to dry bank terrain vertices with upward (`+Y`) normals and manifold boundary stitching (`non_manifold=0`) so bots pathfind continuously across the river.
- **`AIPathFinding/Infantry.qtr` (`1` unified island, version `3`)** & **`Infantry.clb` (`4,154` clusters)**
- **`AIPathFinding/Vehicle.qtr` (`1` unified island, version `3`)** & **`Vehicle.clb` (`1,005` clusters)**
- **`AIPathFinding/AerialHeighMap.ahm` (`128×128 @ 16 m = 2048 m`)**
- Stock-format `AI/AI.ai` and `GameModes/{gpm_coop,sp1,sp2,sp3}/*/AI/StrategicAreas.ai` matching exact `controlPointId` values (`1..6`) with bridge waypoints.

---

## ⚔️ WWII Edition: Ljubljana, May 1945 — *Breakthrough at Golovec* (`slovenia_golovec_ww2` & `slovenia_golovec_ww2_day`)

Two historical **May 7–9, 1945** conversions built for **Forgotten Hope 2 (`fh2`, Refractor 2 engine)** depicting the liberation battle of SE Ljubljana (**7th Slovenian Corps / 29th Herzegovinian Division** vs **Axis Ljubljana Rearguard**) across the fortified **Žica** barbed-wire and bunker ring:

1. **`slovenia_golovec_ww2`** — **Pre-Dawn Asymmetric Breakthrough (May 9, 1945 — 03:30 AM)**
   - Cool twilight lighting and low Ljubljanica river mist (`fogStartEndAndBase 30/420/1/0.72`, `viewDist 460`).
   - Axis starts holding **5 of 6 flags** along the *Žica* bunker belt; Partisans start with **only Golovec - Dobrunje Ridge** (higher ticket pool & faster AI waves).
2. **`slovenia_golovec_ww2_day`** — **Daylight Head-On Conquest (May 8, 1945)**
   - Crisp May daylight (`viewDist 950`) with balanced ownership (`1` HQ each, `4` neutral strongpoints).

- **1,294 Authentic Non-Snow WWII European Buildings (Zero Modern/Fake Assets):** Generated directly from real `.osm_cache/osm_*.xml` footprints + 0.5 m GURS `ndmp/nDMP_*.tif` heights via `scripts/ww2_osm_buildings.py`, using 93 server+client verified FH2 static templates (`village_house_*`, `ru_village_house_*`, `townhouse*`, `barn_*`, `factory_001_cls`, `indst_chimney`, `fh_cablepole_1arm`). Removes off-map *Grad Fužine* placeholders (real Grad Fužine lies ~2.7 km west) and 100% of modern vanilla BF2 buildings.
  - **Real Historic Churches & Cemeteries:** **Sv. Urh** (`eu_church1` at `-852.5, -891.4`, with churchyard gravestones, cross, brick walls, bunker, sandbags & barbed wire) and **Kapela sv. Mihaela** (`horgne_church` at `+388.3, -825.8`, with Sostro cemetery gravestones & cross), plus 3 real OSM Slovenian wayside crosses (`catholic_cross`).
  - **Papirnica Vevče Complex & Railway Spur:** 27 industrial mill halls, 2 brick chimneys, 3 tanks, and **4 parked WWII German DRG rail freight wagons** (`drg_gw_o_halle1/2_static`, `drg_gw_x_erfurt1/2_static`) on the real OSM industrial railway siding.
  - **Immersion & Ground Details:** Bridge approach checkpoints (`fh_crossing_sign`, sandbags, ammo crates, barrels — clear of driving lanes), Partisan Golovec HQ & Zadvor camp tents/crates, **520 rural village-yard farm props** (`firewood`, `haystack*`, `bulge_haystack`, `hayrack`, `common_2wheelscart1`, `common_donkey_cart`, `bicycle`, `barrel_green`) + **78 `france_gardenfence_10m` garden fences**, and cleaned 3D spatial audio (`AmbientObjects.con` with off-map MHE Fužine weir sounds removed).
  - **Visual Vegetation Clearing & Re-baked Lightmaps:** Cleared 56,000+ `Overgrowth.raw` px & 66,000+ `Undergrowth.raw` px (plus 1,112 `OvergrowthCollision.con` trees) inside buildings, yard props, roads/trails/rail, bridge causeways, and CP rings; re-baked all 64 `Lightmaps/tx*.dds`, `SimpleShadowmap.raw`, and `groundhemi.dds` from the real WWII geometry.
- **3 Full-Span Zero-Hole Drivable Bridges (`scripts/ww2_engine_roads.py`):**
  - **Papirnica Vevče Mill Bridge:** FH2 56 m steel truss (`ironbridge`, deck `272.50 m`, abutment error `0.146 m`).
  - **Vevče Main Bridge (Pot heroja Trtnika):** 5 × `woodsteel_bridge_segment` + 2 × `woodsteel_bridge_head` (60 m, deck `273.50 m`, abutment error `0.183 m`).
  - **Zadvor South Crossing:** 3 × `lrg_stonebridge` + 2 × `lrg_stonebridge_head` (60 m, deck `272.30 m`, abutment error `0.060 m`).
  - Solid cosine-eased causeway ramps (`< 14°`) synced across `HeightmapPrimary.raw`, `HeightmapPrimary.mat`, and all 64 patches / 5,461 quadtree boxes in `terraindata.raw`.
- **351 Real FH2 Compiled Engine Roads, Forest Trails & Rail Spur (44.93 km, 91,016 tris, 2.38 MB):** Binary Refractor 2 `0x00010004` `Roads/*_compiled.mesh` splines with zero modern painted asphalt or yellow street centerlines (`scripts/ww2_terrain_patch.py`):
  - **Weathered 1945 Asphalt (`lebisey_mainroad`):** 3.17 km (*Litijska cesta*, *Pot heroja Trtnika*, *Vevška cesta*).
  - **Granite Cobblestones (`zuydcoot_paved` / `zuydcoot_smallpaved`):** 6.29 km (all 3 bridge approaches, *Papirnica Vevče* yard, historic village cores).
  - **Macadam Crushed Gravel (`Ihantala_countryroad` / `Bessin_DirtRoad`):** 24.70 km (residential/rural roads & lanes).
  - **All OSM Forest Trails (`phl_small_path` / `Ihantala_path`):** 8.80 km (6.81 km tracks + 1.99 km forest paths across Golovec Ridge).
  - **Papirnica Vevče Industrial Railway Spur (`tramway`):** 1.96 km (non-snow `fh_tramrails.dds`).
- **Historical *Žica* Fortifications:** Concrete bunkers (`fh_eu_bunker1`, `bunkerbox`), **64 contiguous end-to-end `barbedfence2` panels** in staggered double rows with ~18 m assault-gap funnels (`barbedfence3`), German mine warning signs (`common_minesignal_german`), Czech hedgehogs (`hedgehog`), dragon's teeth (`dragonteeth_1a`), and grounded sandbag parapets (`sandbg_6m`).
- **Infantry-First May 1945 Force Mix & Yugoslav Partisan Uniforms:**
  - **Team 1 (`YU`) — Yugoslav Partisans / JA (NOVJ):** Custom per-level **olive-drab / slate-grey-green wool 3P & 1P uniforms** (`custom_client.zip` recoloring warm-weather `re_light_soldier`, `re_heavy_soldier`, `re_nco_soldier` — zero winter *Telogrieka*), level-local `Kits/YU/YU_*.inc` kits (`IZVIDNIK`, `BRZOSTRELEC`, `STRELEC`, `PUŠKOMITRALJEZEC`, `MINER / PIONIR`, `PROTIOTANKOVSKI`, `VODNIK / KOMANDIR`) + `m3a1_stuart` (1 light tank), `universalcarrier_bren`, `ba_64m`, `willysmb_us`, `studebaker_us6`, `maxim_mg_sandbag`, `zis3_static`, `3inchmortar`, and `sturmboot39` river boats.
  - **Team 2 — Axis Ljubljana Rearguard (Wehrmacht / SS-Police):** `GW` kits (Kar98k, MP40, MG42, Tellermine 43, Panzerfaust 60m, NCO) + `hetzer_1945` (1 light tank destroyer), `sdkfz251_d`, `kubelwagen`, `bmw_r75`, `opelblitz_flak38`, `mg42_lafette`, `mg42_bipod`, `pak40_static`, `flakvierling38`, `81mm_mortar_m1` battery at Papirnica Vevče, and `sturmboot39` river boats.
- **FH2 `mapdata.py` Push Logic & Kit Limits:** Sequential sector-lock Push chain on `slovenia_golovec_ww2` (`Golovec - Dobrunje HQ → Zadvor Žica Line → Zadvor South Crossing → Vevče East / Papirnica Vevče → Vevče North Bank`, `attacker=1`), `ticketLoss`, `NCOrifleData`, and balanced Conquest kit limits on `slovenia_golovec_ww2_day`.
- **WWII Weapon Pickup Crates (10 verified FH2 kits):** Partisan/Allied-aid (`BW_PickUpSupportBrenMK2`, `BW_PickUpAssaultStenMK2`, `BW_PickUpAntitankPiat`, `RE_PickUpAssaultPPSh41`, `RE_PickUpSniper`) vs Axis (`GW_PickUpAssaultStG44`, `GW_PickUpAssaultG43`, `GE_PickUpMG42Lafette`, `GW_PickUpPanzerfaust60m`, `GW_PickUpSniperK98Late`).
- **Custom Flags & Localization:** Per-level Partisan tricolor w/ gold-outlined red star vs clean Wehrmacht Balkenkreuz banner (no swastika), UTF-16LE BOM `.utxt` files with true May 1945 Slovenian/English names inside the 2 km × 2 km map: *Golovec - Dobrunje Ridge (Štab NOVJ)*, *Zadvor Žica Bunker Line*, *Zadvor South Crossing*, *Vevče East Strongpoint*, *Papirnica Vevče (Paper Mill & Axis Command)*, *Vevče North Bank (Papirniški trg)*.
- **Automated Verification (`tests/test_v2_navmesh_and_ww2.py`):** Verifies unified 1-island binary navmeshes, `mapdata.py` AST & push targets, zero modern/fake templates, OSM building alignment & dry grounding, zero-hole bridge lips & slopes, all 351 binary road/trail/rail meshes, zero yellow centerlines, `terraindata.raw` sync, zero visual `Overgrowth`/`Undergrowth` clipping, immersion props, clean `AmbientObjects.con`, and live FH2 server+client archive checks (**244 passed**).
- **Gamemodes:** `gpm_cq`, `gpm_coop`, and `sp1` (16 / 32 / 64 players) plus `sp2`/`sp3` with compiled unified 1-island binary bot navmeshes.
- **Verified Live:** Tested in `fh2_w32ded.exe` (45s clean run per variant) and played live in `ForgottenHope2.exe` + DXVK v2.4.1.

### Launching the WWII Maps

Forgotten Hope 2 Standalone is installed under `/media/ator/Tera/Bf2/FH2_Standalone` (symlinked to `Battlefield 2/mods/fh2`):
```bash
/media/ator/Tera/Bf2/launch_slovenia_ww2.sh
```
To rebuild and redeploy both May 1945 variants:
```bash
python3 scripts/build_slovenia_golovec_ww2.py
```

---

## 📄 License & Data Attributions

- **Elevation Data:** Republic of Slovenia, Ministry of Natural Resources and Spatial Planning, Surveying and Mapping Authority of the Republic of Slovenia (GURS / ARSO) — LiDAR DMR & nDMP via [clss.si](https://clss.si/).
- **Vector Geodata:** © [OpenStreetMap](https://www.openstreetmap.org/) contributors, available under the Open Database License (ODbL).
- **Land-Use Data:** Ministry of Agriculture, Forestry and Food of the Republic of Slovenia (RABA-KGZ).
- **Code & Map Scripts:** Released under the MIT License.
