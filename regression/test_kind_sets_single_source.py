# -*- coding: utf-8 -*-
"""2026-12-26 借想法 A 回归：硬地/容器集合单一来源。

守的错误类：「campus 当硬地」三处重演（veg_hard_diff、
builtfix §5、planting_bed 带体确认）——同一集合抄成多处
字面量，改一处漏一处。守卫：
1. kind_sets 真硬地/带体硬地不含 campus，容器含 campus
   不含 paved，历史集逐字等于旧字面量（不改图面）。
2. 生产源码 AST 扫描：任何元组/列表/集合字面量不得同时
   含 "paved" 与 "campus"（kind_sets.py 定义处白名单）。
   新增硬地集合必须引用 kind_sets，不得新抄字面量。
变异验证：把 campus 加回 TRUE_HARD_KINDS 或在任一生产
文件新写 ("paved","campus") 字面量，本测试变红。
"""
import ast
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

import kind_sets as ks


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name


check("true hard excludes campus",
      "campus" not in ks.TRUE_HARD_KINDS)
check("belt hard excludes campus",
      "campus" not in ks.BELT_HARD_KINDS)
check("container has campus not paved",
      "campus" in ks.CONTAINER_KINDS
      and "paved" not in ks.CONTAINER_KINDS)
check("legacy bf verbatim",
      ks.LEGACY_BF_HARD_KINDS
      == ("paved", "campus", "paved_trees"))
check("legacy identity hard verbatim",
      ks.LEGACY_IDENTITY_HARD_KINDS
      == ("paved", "campus", "paved_trees", "roof"))
check("true hard verbatim",
      ks.TRUE_HARD_KINDS == ("paved", "paved_trees"))
check("belt hard verbatim",
      ks.BELT_HARD_KINDS == ("paved", "construction"))

# 调用点引用同一对象（不是同值副本）
import governance
import ground_identity
check("governance seam is legacy object",
      governance._SEAM_HARD_KINDS
      is ks.LEGACY_SEAM_HARD_KINDS)
check("venue kinds is container object",
      ground_identity.VENUE_KINDS is ks.CONTAINER_KINDS)

WHITELIST = {"kind_sets.py"}
offenders = []
for fn in sorted(os.listdir(ROOT)):
    if not fn.endswith(".py") or fn in WHITELIST:
        continue
    path = os.path.join(ROOT, fn)
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            vals = [e.value for e in node.elts
                    if isinstance(e, ast.Constant)
                    and isinstance(e.value, str)]
            if "paved" in vals and "campus" in vals:
                offenders.append("%s:%d %r"
                                 % (fn, node.lineno, vals))
check("no paved+campus literal outside kind_sets: %s"
      % offenders, not offenders)
print("ALL PASS")
