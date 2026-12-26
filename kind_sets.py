# -*- coding: utf-8 -*-
"""kind 集合单一来源（2026-12-26 借想法 A，Claude 窄版）。

病根：「campus 当硬地」同类错误三处重演（veg_hard_diff、
builtfix §5 邻面回切、planting_bed 带体确认），因同一集合
被抄成多处字面量元组、改一处漏一处。本模块把真硬地与
容器各定义一处，调用点只引用；不同用途不强行合并，历史
口径以 LEGACY_* 具名保留并注明为何含 campus。

裁定（既有，不新增制图规则）：campus 是场地容器、不是硬
地面（v6.62「campus 容器非铺装面」；2026-12-24/25 UBC
账）。凡切割集/夹持确认/硬面差分，只许真硬地；campus
只许出现在容器语境、历史拟合候选与账目分组三类具名集。
回归 test_kind_sets_single_source 源码扫描守此界。
"""

# 真硬地：铺装面本体。切割集/邻面回切/硬面差分用此集，
# 永不含 campus 容器。
TRUE_HARD_KINDS = ("paved", "paved_trees")

# 带体确认硬地：真铺装＋施工面（＋建筑几何另加），
# 不含 campus（容器内重叠恒真，假床凭此逃过滤）。
BELT_HARD_KINDS = ("paved", "construction")

# 场地容器：有人管理的开敞场地身份断言，不是地表。
CONTAINER_KINDS = ("park", "campus")
CAMPUS_CONTAINER_KINDS = ("campus",)

# 历史口径（具名保留，数值与旧字面量逐字一致，不改图面）：
# builtfix 拟合/§3b 裁决候选集含 campus——campus 面本身要
# 规整轮廓；只作候选，退出切割集（§5 用 TRUE_HARD_KINDS）。
LEGACY_BF_HARD_KINDS = ("paved", "campus", "paved_trees")
# 正射身份层硬簇集/平面集须与 v6.61 一致，否则 QE 公园面
# 被连带切除（探针 park 490591→440680 m²）；容器假床改由
# 判级后 campus 容器床过滤，不改身份层集合。
LEGACY_IDENTITY_HARD_KINDS = LEGACY_BF_HARD_KINDS + ("roof",)
LEGACY_IDENTITY_PLANE_KINDS = LEGACY_BF_HARD_KINDS
# 退化缝普查硬面集与 _BF_HARD 同表（只公告不改几何）。
LEGACY_SEAM_HARD_KINDS = LEGACY_BF_HARD_KINDS
# 账目分组「铺装系」：去向矩阵/覆盖排除的分组口径，
# 不是硬地断言。
PAVED_SYSTEM_KINDS = LEGACY_BF_HARD_KINDS
