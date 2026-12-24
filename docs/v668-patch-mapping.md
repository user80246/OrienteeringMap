# v6.68 patch mapping（补丁块 → 裁决/条款 → 开关 → 证据标签）

| 文件／位置 | 依据 | 开关 | 证据标签／账 |
|---|---|---|---|
| generalisation.py `PARK_PATH_501_MIN_W_M`、sprint 步道首支 | Lijian 2026-12-17 18:21(1)；ISSprOM 501/505 定义 | ORIMAP_PAVED_FOOTWAY_501 | `ped_default_basis`（surface_paved / urban_default_paved / park_no_surface_evidence_width_ge_1.8 / …_lt_1.8） |
| generalisation.py 公园主路 ③ | 同上；06:40 城市默认铺装 | 同上 | `main_road_outcome`；urban 默认不被窄径改写（part1 fix） |
| road_standard.py `census_plans`/`declaration_lines` | 可追溯要求（每条规则可追溯） | — | `ped_basis`（字符串键 "501\|依据"） |
| ground_identity_v668.py `register_defaults`/`ortho_vote`/`judge` | 18:21(3) 默认黄色＋正射多数；含糊进实勘清单 | — | 原因码 no_ortho_layer/no_ortho_coverage/ortho_no_majority/ortho_majority_<类>/geometry_op_failed |
| ground_identity_v668.py `_provisional_405_to_pending` | 06:40 provisional_405 记账＋12-18 确认保留 | ORIMAP_PROV405_PENDING | `provisional_405_no_woodland_identity`；待勘账 ID `PB-<hash>` |
| ground_identity_v668.py `finalize_identity` / `write_survey_list` | 18:21(3) 清单每次必写 | — | `.survey.json`（generated_at、geometry_failures、registry_overlap_m2） |
| ground_identity.py `gate_metrics` 钩子＋`survey_ledger` | 门账与成图同批面 | ORIMAP_GEOM_FAIL_GATE（几何失败 fail，其余仅披露） | metrics.survey_ledger |
| ortho_identity.py 缓存签名/原子写/瓦片 continue | 运行产物不入 PR；缺瓦片不中断 | ORIMAP_GRID_CACHE_DIR | `known_frac`、`tile_errors`（进清单 ortho 段） |
| omap_export.py survey 写出＋`reset()` | 清单每次必写；跨次不污染 | — | `.survey.json`；stderr 警告 |
| orienteering_map.py（apply_main_edits.py 4 处锚点） | 默认面登记、finalize 兜底钩子、页脚行 | — | 页脚 Field-check list |
*
!.gitignore
