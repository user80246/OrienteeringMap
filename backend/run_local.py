"""Local-edition entry point: one process, one port, no MongoDB.

Sets ORIMAP_LOCAL=1 (JSON-file store in lib/localdb.py), seeds the demo
account on first start (server lifespan), and serves the API plus the
prebuilt frontend on http://localhost:25117.

Run directly (`python run_local.py`) or via start_editor.bat.
"""

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).parent
PACKAGE_DIR = BACKEND_DIR.parent

os.environ.setdefault("ORIMAP_LOCAL", "1")
os.environ.setdefault("ORIMAP_DATA_DIR", str(PACKAGE_DIR / "data"))
os.environ.setdefault("ORIMAP_FRONTEND_DIST", str(PACKAGE_DIR / "frontend-dist"))

PORT = 25117
VERSION = "本地版 v1.27"

if __name__ == "__main__":
    import uvicorn

    print("=" * 58)
    print(f" 定向地图编辑器 · {VERSION}（OrienteeringMap Editor Local）")
    print(f" 打开浏览器访问：http://localhost:{PORT}")
    print(" 打开即自动登录、直达上次编辑的地图（四工位界面），无需输账号")
    print(" v1.7 新增：第二站「实勘修图」可导入带 GPS 的现场照片——自动落位、拖动修正，逐张判读后一键应用成植被面 / 地物 / 道路等级 / 起点·终点·检查点")
    print(" 第一站可直接生成底图——左侧地图上拖紫色框选范围，点「生成底图」即出图落到图纸上（另需首次启动时装一次生成引擎）")
    print(" 演示账号：demo@omap.cn / demo1234（自动登录用的就是它，手动登录页也可用）")
    print(" 关闭本窗口即停止服务；地图数据保存在 data 文件夹里")
    print(" v1.27：底图高清源保留——生成与上传的底图原件（引擎 600 dpi PNG / 上传原图）完整存进 data/base_images，文档只带 2400 px 预览；第四站打印与 PNG/PDF/SVG 导出自动读原件出图（此前打印只能用预览图，整图约 150 dpi、0.12 mm 磁北线不足 1 px）；内置引擎同步独立版 v6.42（点云低带定级＋双诊断图＋质检细网格复核）。旧图无原件时仍按预览打印，不受影响。")
    print(" v1.26：内置引擎同步独立版 v6.41（植被面保孔渲染＋渲染/指派一致性复核）；修图面填充改不透明真色（铺装画在绿地上不再变色、可通行林地 405 白面真正生效，编辑态带虚线边、打印不带边）；第一站底图只出图体——标题/比例尺条/页脚由稿纸统一出一套，页脚与标题栏的规范标注跟随底图（短距离 ISSprOM / 林地 ISOM），不再双尺混排。")
    print(" v1.20：实勘闭环补上回程腿——第二站新增「导入判读包」：手机实勘助手导出的判读包（判读结论 / 新增地物 / 划界区域 / 照片）按地理锚点一次落图，面板里能看实勘清单的逐项判读状态；图白刷进第二站（与第四站同一套刷白笔迹）；照片导入失败会显示具体原因（如误选了 ZIP 文件）。")
    print(" v1.19：只换引擎——内置底图生成引擎升级到 v6.35：加拿大以外高程默认改走 Copernicus DEM GLO-30（30 米，奥森实测远胜 SRTM），拉不到时自动回退 SRTM 不断图；加拿大 HRDEM 不变。编辑器界面与功能同 v1.18。")
    print(" v1.18：顶栏改自适应换行，窄窗口下「保存工程文件」等按钮不再被挤出屏幕；修图叠印规则——后画的面色不再遮盖底图符号（等高线、道路、地物全部透出）；底图引擎升级到 v6.34（符号随比例尺放大、水系分级、磁北线改规范蓝、岩石符号与植被纹理修正）；界面支持中文 / English 一键切换（顶栏切换，按浏览器语言自动选默认）。")
    print(" v1.17：「发送实勘文件」的地址改为固定不变（弹窗里有二维码，手机扫码即可取包）；第一站的比例尺 / 等高距与「地图设置」合并为一组。")
    print(" v1.14 起服务监听所有网卡：同一局域网 / Tailscale 内的设备也能打开本机地址:25117；")
    print(" 首次启动若 Windows 防火墙弹窗询问 Python 是否允许联网，点「允许」即可。")
    print("=" * 58, flush=True)
    # v1.14: bind all interfaces (was 127.0.0.1) so the editor is
    # reachable from the user's own LAN / Tailscale network — Finch
    # works on the map data through this port while it runs.
    uvicorn.run("server:app", host="0.0.0.0", port=PORT)
