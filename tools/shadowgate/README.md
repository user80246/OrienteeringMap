# tools/shadowgate — 影子门侧车工具链

影子门是**生产期后处理工具链**（侧车），不是引擎的一部分：引擎在渲染期
**不 import** 本目录任何模块，渲染结果不依赖本目录是否存在。

## 职责

对正射亮度边做影子污染审查（三查），落实「道路定位影子免疫则」
（2026-12-02 定案，入轮廓确认 SOP 与制图清单）：

1. 有高差签名的边一律 LAS 横断定位；
2. 影子落区内的正射亮度边永不作定位源，区内描边自动降级待处置；
3. 影区靠设计几何续形；真盲段登记待实勘，不硬画不桥接。

第三查已接线，**只报警**：自动生成候选并报警，落图前须人工复核，
形状指标只作筛查触发，不直接改图。

## 文件

| 文件 | 说明 |
|---|---|
| `sg_common.py` | 公共基础（帧、IO、几何工具） |
| `sg_gate.py` | 影子门主入口 |
| `sg_checks.py` | 一、二查实现 |
| `sg_chk3.py` / `sg_chk3_cal.py` | 第三查实现与标定 |
| `sg_casters.py` | 投影体（树冠/建筑等遮挡源） |
| `sg_blobs.py` | 影斑提取 |
| `sg_esri.py` | Esri 影像接入 |
| `sg_build_mosaic.py` | 正射镶嵌构建 |
| `sg_calibrate.py` / `sg_spectral_cal.py` | 标定（影子掩膜/光谱） |
| `sg_wire.py` | 接线层 |
| `shadow_cal.json` / `spectral_cal.json` / `chk3_cal.json` | 三份标定参数 |
| `gatewire_run.py` | 验收跑道脚本（见下） |

## gatewire_run.py 的性质

`gatewire_run.py` 是**验收跑道**脚本：它在实验室树
（`test-output/engine-landing-2026-11-26/`）的路径约定下运行，
带有实验室路径依赖，随包仅为留存其验收方法与口径，
**不是**包内可独立运行的生产入口。在实验室内，它用于驱动影子门
接线验收；在包内请勿把它当作渲染或生产步骤调用。

## 未随包的实验室材料

验证脚手架属实验室材料，未随包：v1/v3/v4 验证结果
（`v1_result.json`、`v3_result.json`、`v4_v2_result.json` 及对应脚本）、
调试图（`debug_*.png`、`calib_patches.png`、`blobs.json`）、
`ortho_full.npy`、`esri_tiles/`。这些是标定与验证过程产物，
不是运行时输入；标定结论已固化在随包的三份 `*_cal.json` 中。
