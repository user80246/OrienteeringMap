"""生成图版本号标注守卫（Lijian 2026-12-21：以后出图要标明版本号）。

PNG/PDF 页脚、.omap notes、赛道 XML creator、网页徽章/横幅/启动打印、VERSION 文件
必须与 version.py 的 ENGINE_VERSION 一致，禁止硬编码旧版本号。
Run: python regression/test_map_version_label.py
"""
import os
import sys

BASE = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, BASE)
from version import ENGINE_VERSION


def _read(name):
    with open(os.path.join(BASE, name), encoding="utf-8") as f:
        return f.read()


def main():
    assert ENGINE_VERSION.startswith("v"), ENGINE_VERSION
    assert _read("VERSION").strip() == ENGINE_VERSION
    # PNG/PDF 页脚（draw_map 同一 fig.savefig 出 PNG+PDF）
    om = _read("orienteering_map.py")
    assert "from version import ENGINE_VERSION" in om
    assert 'f"Generator {ENGINE_VERSION}. "' in om, "footer version label missing"
    # .omap notes
    oe = _read("omap_export.py")
    assert "from version import ENGINE_VERSION" in oe
    assert "定向地图生成器 {ENGINE_VERSION} .omap" in oe
    # 赛道 XML creator（2026-12-21 下午署名核查抓到硬编码 v6.35）
    cx = _read("course_xml.py")
    assert "from version import ENGINE_VERSION" in cx
    assert 'f"Finch Orienteering Map Generator {ENGINE_VERSION}"' in cx
    assert "v6.35" not in cx
    # OSM 署名：图面页脚、.omap notes、网页瓦片、README 四处齐全
    assert "(c) OpenStreetMap contributors (ODbL)" in om
    assert "© OpenStreetMap contributors" in oe and "(ODbL)" in oe
    assert 'attribution: "© OpenStreetMap contributors"' in _read("web_ui.py")
    assert "© OpenStreetMap contributors，ODbL" in _read("README.md")
    # 网页界面：徽章/横幅/标题占位符 + 启动打印
    ui = _read("web_ui.py")
    assert "from version import ENGINE_VERSION" in ui
    assert ui.count("__ENGINE_VERSION__") >= 4
    assert 'PAGE = PAGE.replace("__ENGINE_VERSION__", ENGINE_VERSION)' in ui
    assert "{ENGINE_VERSION}已启动" in ui
    # 可见标记不得残留旧版本号（历史注释/RELEASE-NOTES 旧版文件除外）
    for name in ("web_ui.py",):
        for line in _read(name).splitlines():
            s = line.strip()
            if s.startswith("#"):
                continue
            assert "v6.66" not in line, (name, line)
    print(f"test_map_version_label PASS ({ENGINE_VERSION})")


if __name__ == "__main__":
    main()
