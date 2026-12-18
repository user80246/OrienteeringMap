# 回归包（v6.42 起随版）

固定回归集，离线可跑，不依赖网络与 OSM：

```
python regression/run_regression.py
```

三项检查：

1. **植被知识库完整性**——`vegetation-db/verify_db.py` 全过（58 条
   rules，含 2026-11-18 落库的低带定值批）。
2. **点云低带特征协议**——`fixtures/qe_window.npz` 是 City 2022
   点云在 QE 公园帧西侧 400×400 m 窗口的特征格裁切（1 m 计数格
   band/tot/gnd/band_c3 ＋ 3 m 格），边车 `.json` 给夹具帧心。
   三格样本与复跑 `feats2022-cells-qe.csv` 逐值对照（容差 2%）；
   整窗 410 候选检出须出高置信候选。
3. **.omap 地理参考自洽**——合成 200 m 见方在 1:5000/10000/15000
   导出后按 OOM 标准正变换量回，跨度比 ≈1（守 2026-11-18
   「.omap 比例尺缺陷」误报的病根：旧计分换算 /100 且漏乘比
   例尺因子）。

夹具来源：`test-output/lowband2022/work/cloud2022-qe.npz`（帧心
49.2417, -123.1120）裁切 e∈[-420,-20]、n∈[-20,380] 窗口，夹具
帧心 = QE 帧心偏移 (e −220 m, n +180 m)。
