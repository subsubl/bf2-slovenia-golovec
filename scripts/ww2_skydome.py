#!/usr/bin/env python3
"""
Generate an authentic 360-degree Ljubljana Basin mountain-horizon skydome
(`2048x512` DXT1 DDS) from real elevation data (AWS Terrarium DEM z=10,
170 km x 135 km centered on 46.043279 N, 14.595297 E).

Captures the true Slovenian skyline:
  - North:      Kamnik-Savinja Alps (Grintovec 2558m, Krvavec, Storžic)
  - Northwest:  Julian Alps & Karawanks (Triglav 2864m)
  - West:       Polhov Gradec Dolomites
  - South:      Krim (1107m) & Mokrc
  - East:       Posavje Hills (Kum 1220m, Janče)
"""

import io
import math
import os
import urllib.request

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

from compile_slovenia_golovec_v2 import make_dxt1_dds

ORIGIN_LAT = 46.043279
ORIGIN_LON = 14.595297
CAM_ELEV_M = 315.0  # Viewpoint slightly above Ljubljana valley floor (272m)
R_EARTH_EFF = 6371000.0 * 1.15  # Earth radius with standard atmospheric refraction


def _latlon_to_tile_xy(lat: float, lon: float, z: int) -> tuple[int, int]:
    n = 2**z
    x = int((lon + 180.0) / 360.0 * n)
    lat_r = math.radians(lat)
    y = int((1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * n)
    return x, y


def _tile_xy_to_latlon(tx: float, ty: float, z: int) -> tuple[float, float]:
    n = 2**z
    lon = tx / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * ty / n))))
    return lat, lon


def load_ljubljana_basin_dem(dem_cache_dir: str) -> tuple[np.ndarray, float, float, float, float]:
    """Load & cache 5x5 z=10 Terrarium DEM tiles around Ljubljana -> (elev_m, lat_max, lat_min, lon_min, lon_max)."""
    os.makedirs(dem_cache_dir, exist_ok=True)
    z = 10
    cx, cy = _latlon_to_tile_xy(ORIGIN_LAT, ORIGIN_LON, z)
    tx0, tx1 = cx - 2, cx + 2
    ty0, ty1 = cy - 2, cy + 2

    mosaic = np.zeros((5 * 256, 5 * 256), dtype=np.float32)
    for dy, ty in enumerate(range(ty0, ty1 + 1)):
        for dx, tx in enumerate(range(tx0, tx1 + 1)):
            cache_p = os.path.join(dem_cache_dir, f"terrarium_{z}_{tx}_{ty}.png")
            if not os.path.isfile(cache_p):
                url = f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{tx}/{ty}.png"
                req = urllib.request.Request(url, headers={"User-Agent": "BF2-Slovenia-Golovec/1.0"})
                with urllib.request.urlopen(req, timeout=12) as resp:
                    data = resp.read()
                with open(cache_p, "wb") as f:
                    f.write(data)
            arr = np.array(Image.open(cache_p).convert("RGB"), dtype=np.float32)
            elev = (arr[:, :, 0] * 256.0 + arr[:, :, 1] + arr[:, :, 2] / 256.0) - 32768.0
            mosaic[dy * 256 : (dy + 1) * 256, dx * 256 : (dx + 1) * 256] = elev

    lat_max, lon_min = _tile_xy_to_latlon(tx0, ty0, z)
    lat_min, lon_max = _tile_xy_to_latlon(tx1 + 1, ty1 + 1, z)
    return mosaic, lat_max, lat_min, lon_min, lon_max


def _sample_dem_raycast(dem: np.ndarray, lat_max: float, lat_min: float, lon_min: float, lon_max: float, is_predawn: bool) -> np.ndarray:
    """Render 2048x512 RGB panorama of the true 360-degree Ljubljana mountain skyline."""
    H_TEX, W_TEX = 512, 2048
    HORIZON_ROW = 496
    PX_PER_DEG = 4.2

    h_dem, w_dem = dem.shape
    m_per_deg_lat = 111132.0
    m_per_deg_lon = 111320.0 * math.cos(math.radians(ORIGIN_LAT))

    # 1. Sky gradient + soft procedural clouds
    yy = np.linspace(0.0, 1.0, H_TEX, dtype=np.float32)[:, None]
    if is_predawn:
        sky_top = np.array([18.0, 26.0, 46.0], dtype=np.float32)
        sky_mid = np.array([34.0, 46.0, 72.0], dtype=np.float32)
        sky_hor = np.array([76.0, 86.0, 112.0], dtype=np.float32)
    else:
        sky_top = np.array([78.0, 126.0, 188.0], dtype=np.float32)
        sky_mid = np.array([138.0, 178.0, 222.0], dtype=np.float32)
        sky_hor = np.array([204.0, 218.0, 232.0], dtype=np.float32)

    sky = np.zeros((H_TEX, W_TEX, 3), dtype=np.float32)
    upper = yy[:, 0] <= 0.65
    t_u = (yy[upper, 0] / 0.65)[:, None, None]
    sky[upper] = (1.0 - t_u) * sky_top + t_u * sky_mid
    lower = ~upper
    t_l = ((yy[lower, 0] - 0.65) / 0.35)[:, None, None]
    sky[lower] = (1.0 - t_l) * sky_mid + t_l * sky_hor

    # Soft seamless horizontal clouds (tile horizontally so u=0 and u=1 match!)
    rng = np.random.default_rng(1945)
    c_low = rng.uniform(0.0, 1.0, (64, 256)).astype(np.float32)
    c_pad = np.concatenate([c_low[:, -32:], c_low, c_low[:, :32]], axis=1)
    c_up = np.array(Image.fromarray(c_pad).resize((W_TEX + 512, H_TEX), Image.Resampling.BICUBIC), dtype=np.float32)
    c_up = gaussian_filter(c_up, sigma=(10.0, 24.0))[:, 256 : 256 + W_TEX]
    cloud_band = np.exp(-((yy - 0.62) / 0.22) ** 2)
    cloud_alpha = np.clip((c_up - 0.50) * 2.2, 0.0, 0.55) * cloud_band
    cloud_col = np.array([92.0, 100.0, 122.0] if is_predawn else [244.0, 246.0, 248.0], dtype=np.float32)
    sky = sky * (1.0 - cloud_alpha[:, :, None]) + cloud_col * cloud_alpha[:, :, None]

    # Subtle eastern pre-dawn glow (around azimuth ~75-115 deg)
    if is_predawn:
        az_cols = np.linspace(0.0, 360.0, W_TEX, endpoint=False, dtype=np.float32)[None, :]
        east_glow = np.exp(-(((az_cols - 95.0) / 48.0) ** 2)) * np.exp(-(((yy - 0.88) / 0.12) ** 2))
        sky += east_glow[:, :, None] * np.array([58.0, 38.0, 26.0], dtype=np.float32)

    # 2. Ray-cast 3 distance bands (far Alps 28-75km, mid ridges 12-28km, near foothills 3-12km)
    az_rad = np.linspace(0.0, 2.0 * math.pi, W_TEX, endpoint=False, dtype=np.float64)
    # Match BF2 Skydome.domeRotation 0: u = az / 360 (0=N, 90=E, 180=S, 270=W)
    sin_az = np.sin(az_rad)
    cos_az = np.cos(az_rad)

    bands = [
        ("far",  np.linspace(28000.0, 72000.0, 90)),
        ("mid",  np.linspace(12000.0, 28000.0, 65)),
        ("near", np.linspace(3000.0,  12000.0, 45)),
    ]

    # Sun direction for subtle slope shading
    sun_x, sun_z = -0.45, -0.48
    sun_len = math.hypot(sun_x, sun_z)
    sun_x /= sun_len
    sun_z /= sun_len

    for b_name, dists in bands:
        max_ang = np.full(W_TEX, -10.0, dtype=np.float64)
        ridge_elev = np.zeros(W_TEX, dtype=np.float64)
        ridge_dist = np.full(W_TEX, 50000.0, dtype=np.float64)
        ridge_slope = np.zeros(W_TEX, dtype=np.float64)

        for d in dists:
            lats = ORIGIN_LAT + (d * cos_az) / m_per_deg_lat
            lons = ORIGIN_LON + (d * sin_az) / m_per_deg_lon
            rows = np.clip(((lat_max - lats) / (lat_max - lat_min) * (h_dem - 1)), 0, h_dem - 2)
            cols = np.clip(((lons - lon_min) / (lon_max - lon_min) * (w_dem - 1)), 0, w_dem - 2)
            r0 = rows.astype(np.int32)
            c0 = cols.astype(np.int32)
            dr = rows - r0
            dc = cols - c0
            h = (
                (1.0 - dr) * (1.0 - dc) * dem[r0, c0]
                + (1.0 - dr) * dc * dem[r0, c0 + 1]
                + dr * (1.0 - dc) * dem[r0 + 1, c0]
                + dr * dc * dem[r0 + 1, c0 + 1]
            )
            drop = (d * d) / (2.0 * R_EARTH_EFF)
            ang_deg = np.degrees(np.arctan2(h - CAM_ELEV_M - drop, d))
            better = ang_deg > max_ang
            if better.any():
                max_ang[better] = ang_deg[better]
                ridge_elev[better] = h[better]
                ridge_dist[better] = d
                # Approximate east-west / north-south gradient for sun illumination
                gx = dem[r0, np.minimum(c0 + 1, w_dem - 1)] - dem[r0, np.maximum(c0 - 1, 0)]
                gz = dem[np.maximum(r0 - 1, 0), c0] - dem[np.minimum(r0 + 1, h_dem - 1), c0]
                ridge_slope[better] = np.clip((gx[better] * sun_x + gz[better] * sun_z) / 140.0, -1.0, 1.0)

        top_rows = np.clip(np.round(HORIZON_ROW - max_ang * PX_PER_DEG).astype(np.int32), 0, H_TEX - 1)
        # Base ridge color with May snowline (>1900m) + aerial haze
        for col_i in range(W_TEX):
            r_top = int(top_rows[col_i])
            if r_top >= H_TEX - 1:
                continue
            h_pk = float(ridge_elev[col_i])
            d_pk = float(ridge_dist[col_i])
            sun_lit = 0.5 + 0.5 * float(ridge_slope[col_i])

            if is_predawn:
                base_col = np.array([28.0, 34.0, 50.0]) if b_name == "near" else np.array([42.0, 50.0, 68.0])
                haze_col = np.array([66.0, 76.0, 98.0])
                haze_f = min(0.75, d_pk / 90000.0)
            else:
                if h_pk >= 1900.0 and b_name == "far":
                    # Snow-dusted May Kamnik-Savinja & Julian Alps
                    snow_w = min(0.75, (h_pk - 1900.0) / 700.0)
                    rock = np.array([96.0, 108.0, 122.0]) + 18.0 * sun_lit
                    snow = np.array([224.0, 230.0, 238.0])
                    base_col = (1.0 - snow_w) * rock + snow_w * snow
                elif b_name == "near":
                    base_col = np.array([66.0, 82.0, 68.0]) + 14.0 * sun_lit
                elif b_name == "mid":
                    base_col = np.array([82.0, 98.0, 104.0]) + 12.0 * sun_lit
                else:
                    base_col = np.array([104.0, 120.0, 138.0]) + 10.0 * sun_lit
                haze_col = np.array([188.0, 204.0, 222.0])
                haze_f = min(0.72, d_pk / 85000.0)

            col_rgb = (1.0 - haze_f) * base_col + haze_f * haze_col
            # Vertical fade into valley mist near bottom of horizon skirt
            rows_idx = np.arange(r_top, H_TEX, dtype=np.float32)
            mist_t = np.clip((rows_idx - HORIZON_ROW + 10.0) / (H_TEX - HORIZON_ROW + 10.0), 0.0, 1.0)[:, None]
            mist_col = np.array([64.0, 74.0, 94.0] if is_predawn else [182.0, 196.0, 210.0], dtype=np.float32)
            sky[r_top:H_TEX, col_i, :] = (1.0 - mist_t) * col_rgb[None, :] + mist_t * mist_col[None, :]

    # Slight 0.6px vertical/horizontal anti-alias on ridge silhouettes
    sky = gaussian_filter(sky, sigma=(0.6, 0.6, 0.0))
    return np.clip(np.round(sky), 0, 255).astype(np.uint8)


def build_ljubljana_skydome_dds(dem_cache_dir: str, is_predawn: bool) -> bytes:
    """Generate 2048x512 DXT1 DDS skydome texture with real Ljubljana mountain horizon."""
    dem, lat_max, lat_min, lon_min, lon_max = load_ljubljana_basin_dem(dem_cache_dir)
    rgb = _sample_dem_raycast(dem, lat_max, lat_min, lon_min, lon_max, is_predawn=is_predawn)
    return make_dxt1_dds(rgb, flags=0x00081007, mipmaps=False)
