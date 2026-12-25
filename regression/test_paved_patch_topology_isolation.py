# -*- coding: utf-8 -*-
"""2026-12-24 回归：铺装斑块提取拓扑异常逐域隔离。

根因（501 铺装面丢失）：paved_patches 旧实现整段 try
包住连通域循环，web_u/drawn_u 含无效面时单个连通域的
intersection/difference 抛 TopologyException，57 处
影像铺装斑块整段丢失（QE 实测，501 面并集随之回落
约 12,000 m²）。通用守则：一面无效不得陪葬整道工序
——操作数先修复、运算逐域隔离、跳过计数公告。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from PIL import Image
from shapely.geometry import Polygon, box

import ortho_imagery as om


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name


# ---- _repair_geom / _safe_geom_op ----
bowtie = Polygon([(0, 0), (100, 100), (100, 0), (0, 100)])
check("bowtie is invalid", not bowtie.is_valid)
fixed = om._repair_geom(bowtie)
check("repair yields valid geom", fixed.is_valid
      and fixed.area > 0)
inter = om._safe_geom_op("intersection", box(10, 10, 40, 40),
                         bowtie)
check("safe intersection with invalid operand",
      inter is not None and inter.area > 0)
diff = om._safe_geom_op("difference", box(0, 0, 100, 100),
                        bowtie)
check("safe difference with invalid operand",
      diff is not None and diff.area > 0)
check("safe op None operand", om._safe_geom_op(
    "difference", box(0, 0, 10, 10), None).area == 100.0)

# ---- paved_patches: invalid web_u/drawn_u must not
# ---- lose every patch
om._latlon_of = lambda px, py, meta: (py, px)  # noqa: E731
obj = om.OrthoImagery.__new__(om.OrthoImagery)
obj.ok = True
obj.proj = lambda la, lo: (lo, la)  # noqa: E731
obj.meta = {"z": 19, "xa": 0, "ya": 0}
logs = []
obj.log = logs.append
img = np.full((200, 200, 3), 200, dtype=np.uint8)
obj.img = Image.fromarray(img)
mask = np.zeros((200, 200), bool)
mask[20:60, 20:60] = True
mask[35:45, 35:45] = False
mask[120:160, 120:160] = True
mask[135:145, 135:145] = False
obj._paved = mask

web_u = Polygon(
    [(-100, -100), (500, -100), (500, 500), (-100, 500)],
    holes=[[(600, 600), (700, 600), (700, 700),
            (600, 700)]])
drawn_u = Polygon(
    [(0, 0), (50, 0), (50, 50), (0, 50)],
    holes=[[(80, 80), (90, 80), (90, 90), (80, 90)]])
check("drawn_u invalid (hole outside shell)",
      not drawn_u.is_valid)
patches = obj.paved_patches(web_u, drawn_u, min_area=30.0)
check("patches survive invalid operands", len(patches) >= 1)
check("patch area sane",
      sum(p.area for p in patches) > 100.0)
print("patches:", len(patches),
      "area:", round(sum(p.area for p in patches), 1),
      "logs:", logs)
print("ALL PASS")
