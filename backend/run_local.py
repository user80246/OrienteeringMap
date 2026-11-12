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
VERSION = "本地版 v1.13"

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
    print("=" * 58, flush=True)
    uvicorn.run("server:app", host="127.0.0.1", port=PORT)
