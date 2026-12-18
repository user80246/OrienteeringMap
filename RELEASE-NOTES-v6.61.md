# OrienteeringMap v6.61 版本说明

- **版本**：OrienteeringMap v6.61
- **日期**：2026-12-09
- **形态**：通用引擎本体 ＋ QE 地区配置（`config/qe/`）的完整发布包。
本文件与 `RESIDUALS-v6.61.md`（已知未决）随包交付，请一并阅读。
前版说明 `RELEASE-NOTES-v6.60.md` 亦随包保留备查。

## 本版定位

v6.61 是「依赖门禁修复轮」：**v6.60 ＋ 仅此一修**——补全启动时
的依赖门禁，让缺 scipy 的机器在生成前就得到明确提示、并能自动
补装，不再是界面照常打开、点「生成地图」才中途崩溃。引擎内容与
画法口径与 v6.60 完全一致，本版不改任何判级、画法与验收口径，
不改引擎代码本身。

## 故障与根因

- **现象**：用户 2026-12-09 14:12 在 v6.60 上点「生成地图」后报
  `生成失败：ModuleNotFoundError: No module named 'scipy'. Did you
  mean: 'copy'?` 而中断（截图为证）。界面本身正常打开，失败发生在
  生成中途。
- **根因**：`start_webui.bat` 的组件检查只列 5 个库
  （`matplotlib, shapely, requests, pyproj, rasterio`），**scipy
  和 laspy 不在检查名单里**。机器缺 scipy 时，启动脚本跳过
  `pip install -r requirements.txt`，界面正常打开；生成时引擎子进
  程 `orienteering_map.py` 经 `grading_chain.py` 等顶层 import
  触到 scipy 才崩。`requirements.txt` 明明列有 scipy 和 laspy，
  `environment-lock.json` 也登记了 scipy——门禁名单与依赖清单
  不一致，是本轮的根因。
- **scipy 是硬依赖**：顶层 import 在 `grading_chain.py:62-63`
  （ndimage + cKDTree）、`ortho_identity.py:35`、
  `texture_r107.py:54-55`、`veg_exp_r105.py:16`、
  `integration_r127.py:40`，另有 `orienteering_map.py`、
  `generalisation.py`、`lidar_lowband.py`、`ortho_imagery.py` 里的
  十余处懒加载，用到的函数包括 label、binary_dilation/closing/
  opening/erosion、uniform_filter、distance_transform_edt、
  gaussian_filter、zoom、map_coordinates、grey_opening、find_peaks、
  cKDTree。给这些写 numpy 回退是大改动、高回归风险，**不在本轮
  范围**，scipy 仍为硬依赖。

## 本版改动

三道防线，同一根因：

1. **`start_webui.bat` 门禁扩到 requirements.txt 的全部 import**：
   检查行改为
   `python -c "import matplotlib, shapely, requests, pyproj, rasterio, numpy, scipy, laspy" 2>nul || pip install -r requirements.txt`，
   保持「先快速 import 检查，缺了才 pip install」的原有模式。
   缺 scipy 的机器下次用该脚本启动时会自动补装（需联网；Windows
   上 scipy 用官方 wheel 安装），不再跳过。
2. **`web_ui.py` 启动预检**：启动时验证上述必需 import。
   缺关键依赖时，页面右侧面板顶部显示红色中文提示（缺了哪个组件
   ＋一行修复办法：用 `start_webui.bat` 重新启动，或运行
   `pip install -r requirements.txt`），启动控制台同步打印同一警告。
3. **生成门禁＋报错改写**：点「生成地图」时先重新探测依赖，缺关键
   依赖直接返回中文提示，**不启动引擎子进程**；引擎子进程万一仍报
   `ModuleNotFoundError`，其尾行同样改写为中文提示，永不再把原始
   traceback 抛到界面上。
- **laspy 的定位**（已核查）：全包 grep 只有
  `lidar_lowband.py:1273` 一处 import，在 `_grid_from_las` 函数内
  懒加载；该函数只在用户自备 LAS/LAZ 目录（`ORIMAP_LIDAR_DIR`）
  时现算低带格。正常出图走随包 `lidar_data/*.npz` 预计算格，不触
  laspy。故 laspy **进门禁补装名单，但不列为阻断生成的关键依赖**：
  缺 laspy 时页面只给一条「可选组件」提示，生成照常进行。
- **版本号升为 v6.61**：`web_ui.py` 标记 6 处（文件头、顶部徽标、
  版本文字、改进横幅改写为本版修复说明、启动打印两行），与 v6.60
  的做法一致。
- **未动**：引擎代码（`orienteering_map.py` 等）一字未动；判级、
  画法、验收口径一律不变；`requirements.txt`、
  `environment-lock.json` 不变（本来就列有 scipy/laspy）。

## 验证（2026-12-09，修后，从解压后的 shipped zip 做）

- **无 scipy 模拟（import 拦截器）**：从解压包启动，拦截器让
  `import scipy` 失败。页面顶部出现红色中文提示（缺 scipy＋修复
  办法），点「生成地图」后任务立即返回同一中文提示，未启动引擎
  子进程、无 traceback。拦截器撤掉后同一包正常启动、无提示。
- **自愈路径（干净 venv）**：全新 venv 里 `python -c "import scipy"`
  失败；按门禁逻辑触发 `pip install scipy` 成功，之后 import 通过。
  （门禁的完整命令是 `pip install -r requirements.txt`，本轮在 venv
  里另对 scipy 单项验证了自愈；全量 requirements 安装与 v6.60 验收
  环境一致，不另测。）
- **伦敦海德公园回归**（v6.60 回归用例，修后 v6.61 解压包）：
  （51.5074, −0.1657），400×400 m，1:4000，`--interval 2`，sprint，
  `--no-course`，GLO-30 路径，约 9 分钟完整出图（日志末行「完成」，
  15 个产物齐全）；PNG 1,334,774 字节（2692×3188 RGBA）、
  PDF 6,838,129 字节、OMAP 237,252 字节。内容级与 v6.60 一致：
  OSM 同为 227 要素、判级台账与控制说明文件逐字节一致、正射身份
  层两轮均因瓦片不可用而明示跳过。像素级有微弱差异（1.14% 像素
  有变化、0.056% 变化明显）：引擎一字未动，属 12 月 8 日→9 日之间
  实时数据源的漂移，非回归信号。
- **zip 清单核对**：包内文件与 v6.60 包清单一致，仅新增
  `RELEASE-NOTES-v6.61.md` 与 `RESIDUALS-v6.61.md`；内容有变的文件仅
  `web_ui.py`、`start_webui.bat`（＋2 个新说明文件），其余文件与
  v6.60 包逐字节一致；无 `.tile-cache`／`__pycache__`／`*.pyc`。
  成品 md5 见交付报告。

## 已知未决

见 `RESIDUALS-v6.61.md`（以 v6.60 清单为底结转，本版只修门禁，
未决项无一关闭）。
