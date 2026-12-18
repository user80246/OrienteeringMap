# -*- coding: utf-8 -*-
"""Shadowgate common: stage-frame geometry, ortho access, LAS access.

Frames: stage frame = UTM - (491847.85, 5454331.47), pure translation
(same convention as strip2-work/s1_mosaic.py and shadowmap-work).
Ortho sources (own backend data only):
  - lot native mosaic: shadowmap-work/lot_ortho.npy, 0.075 m/px,
    E0=-75, N1=-50 (top), shape (3,2067,1867) -> E[-75,65] x N[-205,-50]
  - full-frame mosaic built by sg_build_mosaic.py at 0.3 m/px,
    E[-270,110] x N[-275,160], saved as ortho_full.npy in this dir.
LAS: shadowmap-work/las_lib.py (r7 platform window, stage frame,
E[-261,100] x N[-210,149]); ground cls=2 profiles, 0.9 m ball median.
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
LAND = os.path.dirname(HERE)
ENG = os.path.dirname(os.path.dirname(LAND))
SMW = os.path.join(LAND, "shadowmap-work")
sys.path.insert(0, SMW)

OX, OY = 491847.85, 5454331.47

# ---- lot native ortho (0.075 m/px) ----
LOT_E0, LOT_N1, LOT_RES = -75.0, -50.0, 0.075
_lot = np.load(os.path.join(SMW, "lot_ortho.npy"))  # (3,H,W) uint8
LOT_RGB = _lot
LOT_LUM = (0.299 * _lot[0].astype(np.float32)
           + 0.587 * _lot[1].astype(np.float32)
           + 0.114 * _lot[2].astype(np.float32))
LOT_EXG = (2.0 * _lot[1].astype(np.float32) - _lot[0].astype(np.float32)
           - _lot[2].astype(np.float32))


def lot_px(E, N):
    """stage -> (col,row) float pixel coords in lot arrays."""
    return (E - LOT_E0) / LOT_RES - 0.5, (LOT_N1 - N) / LOT_RES - 0.5


def sample_bilinear(arr, E, N, lot=True):
    """Bilinear sample of a 2D array at stage coords (array of E,N)."""
    E = np.asarray(E, float); N = np.asarray(N, float)
    if lot:
        x, y = lot_px(E, N)
    else:
        x, y = full_px(E, N)
    H, W = arr.shape
    x0 = np.floor(x).astype(int); y0 = np.floor(y).astype(int)
    fx = x - x0; fy = y - y0
    ok = (x0 >= 0) & (y0 >= 0) & (x0 < W - 1) & (y0 < H - 1)
    x0c = np.clip(x0, 0, W - 2); y0c = np.clip(y0, 0, H - 2)
    v = (arr[y0c, x0c] * (1 - fx) * (1 - fy) + arr[y0c, x0c + 1] * fx * (1 - fy)
         + arr[y0c + 1, x0c] * (1 - fx) * fy + arr[y0c + 1, x0c + 1] * fx * fy)
    return np.where(ok, v, np.nan)


# ---- full-frame ortho (0.3 m/px), built by sg_build_mosaic.py ----
FULL_E0, FULL_N1, FULL_RES = -270.0, 160.0, 0.3
_full_path = os.path.join(HERE, "ortho_full.npy")
if os.path.exists(_full_path):
    _f = np.load(_full_path)
    FULL_RGB = _f
    FULL_LUM = (0.299 * _f[0].astype(np.float32)
                + 0.587 * _f[1].astype(np.float32)
                + 0.114 * _f[2].astype(np.float32))
    FULL_EXG = (2.0 * _f[1].astype(np.float32) - _f[0].astype(np.float32)
                - _f[2].astype(np.float32))
else:
    FULL_RGB = FULL_LUM = FULL_EXG = None


def full_px(E, N):
    return (E - FULL_E0) / FULL_RES - 0.5, (FULL_N1 - N) / FULL_RES - 0.5


def lum_at(E, N, lot=False):
    return sample_bilinear(LOT_LUM if lot else FULL_LUM, E, N, lot=lot)


def exg_at(E, N, lot=False):
    return sample_bilinear(LOT_EXG if lot else FULL_EXG, E, N, lot=lot)


def in_lot(E, N):
    return (-75.0 <= E <= 65.0) and (-205.0 <= N <= -50.0)


def best_lum(E, N):
    """Native 0.075 m/px sampling where tiles cover, else 0.3 mosaic."""
    E = np.asarray(E, float); N = np.asarray(N, float)
    v = nat_lum(E, N)
    m = ~np.isfinite(v)
    if np.any(m):
        v = np.where(m, lum_at(E, N, lot=False), v)
    return v


def best_exg(E, N):
    E = np.asarray(E, float); N = np.asarray(N, float)
    v = nat_exg(E, N)
    m = ~np.isfinite(v)
    if np.any(m):
        v = np.where(m, exg_at(E, N, lot=False), v)
    return v


# ---- native-res (0.075 m/px) patch cache from CoV GeoTIFFs ----
# Tiles of 60 m with the grid origin at (FULL_E0, -275). Sampling a
# point loads its tile (rasterio.merge over the tile bounds) once.
import glob as _glob
from rasterio import open as _ropen
from rasterio.merge import merge as _merge

NAT_RES = 0.075
NAT_TILE = 60.0
NAT_OE, NAT_ON = FULL_E0, -275.0  # grid origin (west, south)
_nat_cache = {}
_tiles = sorted(_glob.glob(ENG + "/datasets/cov-ortho-2022/geotiff/*.tif"))


def _nat_tile(i, j):
    if (i, j) in _nat_cache:
        return _nat_cache[(i, j)]
    e0 = NAT_OE + i * NAT_TILE; n0 = NAT_ON + j * NAT_TILE
    box = (OX + e0 - 1.0, OY + n0 - 1.0,
           OX + e0 + NAT_TILE + 1.0, OY + n0 + NAT_TILE + 1.0)
    srcs = [_ropen(t) for t in _tiles]
    try:
        arr, tr = _merge(srcs, bounds=box, res=NAT_RES, indexes=[1, 2, 3])
    finally:
        for s in srcs:
            s.close()
    lum = (0.299 * arr[0].astype(np.float32)
           + 0.587 * arr[1].astype(np.float32)
           + 0.114 * arr[2].astype(np.float32))
    exg = (2.0 * arr[1].astype(np.float32) - arr[0].astype(np.float32)
           - arr[2].astype(np.float32))
    _nat_cache[(i, j)] = (lum, exg, e0 - 1.0,
                          n0 + NAT_TILE + 1.0)  # E_left, N_top
    return _nat_cache[(i, j)]


def _sample_nat(which, E, N):
    E = np.atleast_1d(np.asarray(E, float)); N = np.atleast_1d(np.asarray(N, float))
    out = np.full(E.shape, np.nan)
    ii = np.floor((E - NAT_OE) / NAT_TILE).astype(int)
    jj = np.floor((N - NAT_ON) / NAT_TILE).astype(int)
    for key in set(zip(ii.ravel(), jj.ravel())):
        m = (ii == key[0]) & (jj == key[1])
        try:
            lum, exg, e_left, n_top = _nat_tile(*key)
        except Exception:
            continue
        arr = lum if which == "lum" else exg
        x = (E[m] - e_left) / NAT_RES - 0.5
        y = (n_top - N[m]) / NAT_RES - 0.5
        H, W = arr.shape
        x0 = np.floor(x).astype(int); y0 = np.floor(y).astype(int)
        fx = x - x0; fy = y - y0
        ok = (x0 >= 0) & (y0 >= 0) & (x0 < W - 1) & (y0 < H - 1)
        x0c = np.clip(x0, 0, W - 2); y0c = np.clip(y0, 0, H - 2)
        v = (arr[y0c, x0c] * (1 - fx) * (1 - fy)
             + arr[y0c, x0c + 1] * fx * (1 - fy)
             + arr[y0c + 1, x0c] * (1 - fx) * fy
             + arr[y0c + 1, x0c + 1] * fx * fy)
        out[m] = np.where(ok, v, np.nan)
    return out


def nat_lum(E, N):
    return _sample_nat("lum", E, N)


def nat_exg(E, N):
    return _sample_nat("exg", E, N)
