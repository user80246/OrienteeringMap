# -*- coding: utf-8 -*-
"""Esri World Imagery (z19) lot-window mosaic for cross-date checks.
Same tile scheme as the engine's ortho_imagery.py. Stage->latlon via
EPSG:26910 inverse on (origin + stage). Cached under esri_tiles/.
"""
import io
import math
import os
import urllib.request

import numpy as np
from PIL import Image
from pyproj import Transformer

import sg_common as C

TILE_URL = ("https://server.arcgisonline.com/ArcGIS/rest/services/"
            "World_Imagery/MapServer/tile/{z}/{y}/{x}")
Z = 19
_to_ll = Transformer.from_crs("EPSG:26910", "EPSG:4326", always_xy=True)
CACHE = os.path.join(C.HERE, "esri_tiles")
os.makedirs(CACHE, exist_ok=True)


def _tile_xy(lat, lon, z):
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.log(math.tan(math.radians(lat))
             + 1 / math.cos(math.radians(lat))) / math.pi) / 2.0 * n)
    return x, y


def _fetch(x, y):
    p = os.path.join(CACHE, f"{Z}_{x}_{y}.jpg")
    if not os.path.exists(p):
        req = urllib.request.Request(TILE_URL.format(z=Z, x=x, y=y),
                                     headers={"User-Agent": "Mozilla/5.0"})
        data = urllib.request.urlopen(req, timeout=30).read()
        open(p, "wb").write(data)
    return np.asarray(Image.open(p).convert("RGB"))


# window: stage E[-70,10] x N[-140,-55]
E0, E1, N0, N1 = -70.0, 10.0, -140.0, -55.0
_corners = [(E0, N0), (E0, N1), (E1, N0), (E1, N1)]
_ll = [_to_ll.transform(C.OX + e, C.OY + n) for e, n in _corners]
lon_min = min(p[0] for p in _ll); lon_max = max(p[0] for p in _ll)
lat_min = min(p[1] for p in _ll); lat_max = max(p[1] for p in _ll)
_tx0, _ty0 = _tile_xy(lat_max, lon_min, Z)
_tx1, _ty1 = _tile_xy(lat_min, lon_max, Z)
_mos = None
for ty in range(_ty0, _ty1 + 1):
    row = []
    for tx in range(_tx0, _tx1 + 1):
        row.append(_fetch(tx, ty))
    if _mos is None:
        _mos = row
    else:
        for i, t in enumerate(row):
            _mos[i] = np.vstack([_mos[i], t])
ESRI_RGB = np.hstack(_mos)  # (H,W,3)
_n = 2 ** Z
_W = ESRI_RGB.shape[1]; _H = ESRI_RGB.shape[0]


def esri_px(E, N):
    """stage coords -> Esri mosaic pixel (col,row) floats."""
    lon, lat = _to_ll.transform(C.OX + np.asarray(E, float),
                                C.OY + np.asarray(N, float))
    gx = (lon + 180.0) / 360.0 * _n - _tx0
    gy = (1.0 - np.log(np.tan(np.radians(lat))
                       + 1 / np.cos(np.radians(lat))) / np.pi) / 2.0 * _n - _ty0
    return gx * 256 - 0.5, gy * 256 - 0.5


ESRI_LUM = (0.299 * ESRI_RGB[:, :, 0].astype(np.float32)
            + 0.587 * ESRI_RGB[:, :, 1].astype(np.float32)
            + 0.114 * ESRI_RGB[:, :, 2].astype(np.float32))
ESRI_EXG = (2.0 * ESRI_RGB[:, :, 1].astype(np.float32)
            - ESRI_RGB[:, :, 0].astype(np.float32)
            - ESRI_RGB[:, :, 2].astype(np.float32))


def _sample(arr, E, N):
    x, y = esri_px(E, N)
    x0 = np.floor(x).astype(int); y0 = np.floor(y).astype(int)
    fx = x - x0; fy = y - y0
    ok = (x0 >= 0) & (y0 >= 0) & (x0 < _W - 1) & (y0 < _H - 1)
    x0c = np.clip(x0, 0, _W - 2); y0c = np.clip(y0, 0, _H - 2)
    v = (arr[y0c, x0c] * (1 - fx) * (1 - fy) + arr[y0c, x0c + 1] * fx * (1 - fy)
         + arr[y0c + 1, x0c] * (1 - fx) * fy + arr[y0c + 1, x0c + 1] * fx * fy)
    return np.where(ok, v, np.nan)


def lum_at(E, N):
    return _sample(ESRI_LUM, E, N)


def exg_at(E, N):
    return _sample(ESRI_EXG, E, N)
