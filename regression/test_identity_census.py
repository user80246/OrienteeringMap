# -*- coding: utf-8 -*-
"""2026-12-25 任务3 回归：identity_census 身份账目闭合。

- olive 账覆盖全部 520 映射 kind（garden/flowerbed/
  planting_bed/island/短距离 residential），并集不双计；
  forest 式样 residential 不计 520。
- pending 池逐 kind + 与草坪身份/橄榄/park-open 重叠审计；
  pending∩草坪身份 >1 m² 置守卫 flag。
- 只记账：输入面不被修改。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shapely.geometry import box

import ground_identity as gi


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name


frame = box(0, 0, 100, 100)
areas = [
    ("garden", box(0, 0, 10, 10)),          # 100
    ("flowerbed", box(5, 0, 15, 10)),       # 100, 与 garden 重叠 50
    ("planting_bed", box(20, 0, 30, 10)),   # 100
    ("residential", box(40, 0, 60, 10)),    # 200
    ("park", box(0, 50, 100, 100)),         # 开敞地面
    ("forest_provisional", box(0, 50, 50, 100)),  # 2500 压 park
    ("garden_unconfirmed", box(70, 0, 80, 10)),   # 100
]
canopy = [("veg_pending", box(80, 50, 100, 100))]  # 1000
lawn_u = box(0, 50, 20, 100)  # 草坪身份与 provisional 重叠 1000

before = [(k, p.area) for k, p in areas + canopy]
st = gi.identity_census(areas, canopy, frame,
                        lawn_identity_u=lawn_u, style="sprint")
check("olive by kind garden", st["olive_520_by_kind_m2"]["garden"] == 100)
check("olive by kind residential sprint",
      st["olive_520_by_kind_m2"]["residential"] == 200)
check("olive union no double count",
      st["olive_520_union_m2"] == 450)  # 150+100+200
check("pending provisional booked",
      st["pending_by_kind_m2"]["forest_provisional"] == 2500)
check("pending garden_unconfirmed booked",
      st["pending_by_kind_m2"]["garden_unconfirmed"] == 100)
check("pending union", st["pending_union_m2"] == 3600)
check("pending overlap lawn identity",
      st["pending_overlap_m2"]["lawn_identity"] == 1000)
check("lawn overlap flag set", st["lawn_identity_overlap_flag"])
check("pending overlap park_open",
      st["pending_overlap_m2"]["park_open_ground"] == 3500)
check("inputs untouched",
      [(k, p.area) for k, p in areas + canopy] == before)

st_f = gi.identity_census(areas, canopy, frame, style="forest")
check("forest style residential not 520",
      "residential" not in st_f["olive_520_by_kind_m2"]
      and st_f["olive_520_union_m2"] == 250)
check("no lawn identity -> no flag",
      not st_f["lawn_identity_overlap_flag"]
      and st_f["pending_overlap_m2"]["lawn_identity"] == 0)

# 图框裁剪：框外面不入账
st_c = gi.identity_census(
    [("garden", box(90, 0, 200, 10))], [], frame)
check("frame clipped", st_c["olive_520_union_m2"] == 100)

print("ALL PASS")
