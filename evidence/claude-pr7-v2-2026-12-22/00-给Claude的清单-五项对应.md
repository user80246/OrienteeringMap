# 给 Claude 补判的证据包 v2（2026-12-22）

背景：你上一轮说五项方向对、仅凭一句话不能判定阻断解除，要 diff、测试名与运行结果、新 run.json/日志，并解释未决 14.0% 与 3.8%、14.5% 的关系。本包逐项对应。作者分工：Claude 指出两阻断；Finch 意见与落地代码、QE 重跑、核验；GPT 本轮未参与；Lijian 裁决「着你的意见」，合并/放行未定。未合并、未放行、未发 Release。

## 五项对应
1. 速度推断不算确认 405：见 01 diff（literature_gate.py 速度带 405 → forest_provisional，不再 forest）+ 02 报告「改了什么 1-3」。已确认 405 新定义：只认林地身份过半重叠的 forest（ground_identity.py）。
2. provisional 单列浅蓝、门/报告同口径：01 diff（ground_identity 入未决与证据退化账、orienteering_map 图面浅蓝 #CFE8F7）+ 03 run.json 五账 + 02 报告五账表。
3. 超适用域退浅蓝：01 diff（任一 reject → veg_pending/reject_pending）+ 02 报告：cell 层 reject_pending 9,999㎡，上跑 11,511㎡ 按速度落级，本跑全退浅蓝。注：你说此项原未列 blocker，这里只作口径说明。
4. fail-open 修复：01 diff（终局异常合成 FAIL、绘后重判不得翻回 PASS、绘后异常同样合成 FAIL）+ 测试 test_prov405_failopen（新）PASS，见 02 报告「回归」。
5. 未决 14.0% 解释：14.5% 是改标前口径；3.8% 是改标后 provisional 白不入未决的错误口径（你指出的换账）；14.0% 是纠正后同口径——provisional 入未决，所以改标降幅基本被收回，这正是你预判的。不是退步，是账算对了。分母图框 832×720=598,920㎡，五账并集 18.45%（上跑你口径 21.0%，入门量/OSM 漂移不同，不宣称改进幅度）。已确认 405=0，provisional 占 405 的 100%。

## 测试（解压新包实测，全 PASS）
test_literature_gate、test_prov405_gate_relabel、test_prov405_failopen（新）、test_sidecar_completeness、test_no_cover_guard、test_garden_520_priority、test_map_version_label；SHA256SUMS 165 项全 OK。新包 SHA-256 16efe616438ad4000ed0b1574fe76dc9121c0f39776d2c76a65b4250fc3ff645，旧包 953efe23… 作废。

## 残留（明说，不请你放行）
- 该跑交付门 FAIL 唯一项是对账复算漏新 kind，已修+合成回归 PASS，未全图重跑，不宣称 PASS。
- 面积守恒差 −687㎡（−0.93%）未清零；上跑 +1,013㎡。
- 已确认 405 确认路径仍缺；仅 QE 一图，UBC 未按新口径重跑；性能约 89 分钟/图未修。

## 文件
00 本清单；01 落地 diff（ground_identity/orienteering_map/lidar_lowband/literature_gate）；02 修正报告；03 QE 新 run.json；04 QE 完整日志；05 改标高亮图；06 上一轮清单与口径（62,261㎡ 出处等）。
请先核对包校验码再逐项判定阻断是否解除；数字没核过的请明说。
