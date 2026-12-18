# -*- coding: utf-8 -*-
"""Build the full-frame stage ortho mosaic (0.3 m/px) from CoV 2022
GeoTIFF tiles (own backend data), stage = UTM - origin translation."""
import glob
import numpy as np
from rasterio import open as ropen
from rasterio.merge import merge

import sg_common as C

tiles = sorted(glob.glob(C.ENG + "/datasets/cov-ortho-2022/geotiff/*.tif"))
box = (C.OX + C.FULL_E0, C.OY - 275.0, C.OX + 110.0, C.OY + C.FULL_N1)
srcs = [ropen(t) for t in tiles]
arr, tr = merge(srcs, bounds=box, res=C.FULL_RES, indexes=[1, 2, 3])
for s in srcs:
    s.close()
print("mosaic", arr.shape, "res", tr.a, "origin", tr.c, tr.f)
np.save(C.HERE + "/ortho_full.npy", arr)
