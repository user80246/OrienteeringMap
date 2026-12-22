"""IOF XML v3（CourseData）赛道导出。

把一条已生成的路线导出成国际定向联盟数据标准 3.0 的 CourseData
XML，可被 Purple Pen、OCAD、赛事计时系统等直接导入。只导数据，
不写 .ppen，不做回读导入。

坐标基准（重要，导入方按这个口径对位）：
- ``Position``：WGS84 经纬度。由主程序 Projector.inverse 把内部
  投影坐标还原，与成图用的是同一套投影。
- ``MapPosition``：IOF v3 规范口径——原点在「地图范围（图框）的
  左上角」，x 向右、y 向下，单位毫米。本程序内部坐标是以图幅
  中心为原点、单位为米、y 向上的投影坐标，换算为：
      x_mm = (x + half_w) * 1000 / scale
      y_mm = (half_h - y) * 1000 / scale
  图幅纸面尺寸 = 2*half_w*1000/scale × 2*half_h*1000/scale 毫米。
  出图恒北上（v6.17 起图框旋转整体取消），MapPosition 即打印
  图面坐标，与图面一致。

条目口径：
- 起点/终点在 <Control> 列表里以 type="Start"/"Finish" 出现，
  Id 分别用 "S"/"F"（生成器的起终点没有点代码）；检查点 Id =
  点代码（字符串）。
- <CourseControl> 的 LegLength = 从上一点到本点的直线距离（米，
  与 -controls.txt / 说明表 leg 栏同一口径，逐段取整）；起点行
  无 LegLength。Course 的 Length = 全长取整，Climb = 主程序由
  高程数据估算的参考爬升（取整）——这是生成器既有数据，非编造；
  高程不可用时主程序给 0，此处照写。
"""

import math
import time
import xml.etree.ElementTree as ET
from datetime import datetime

from version import ENGINE_VERSION  # creator 版本号单一出处，禁止硬编码

NS = "http://www.orienteering.org/datastandard/3.0"
ET.register_namespace("", NS)


def _el(parent, tag, text=None, **attrib):
    e = ET.SubElement(parent, f"{{{NS}}}{tag}", attrib)
    if text is not None:
        e.text = str(text)
    return e


def export_course_xml(out_path, seq, codes, proj, half_w, half_h,
                      scale, name, total, climb):
    """seq = [起点] + 检查点 + [终点]，元素为 (x, y, 特征名) 投影坐标
    （米，图幅中心原点）；codes = 检查点代码列表（与 seq[1:-1] 对齐）。
    返回写出的文件路径字符串。"""
    ids = ["S"] + [str(c) for c in codes] + ["F"]
    types = ["Start"] + ["Control"] * len(codes) + ["Finish"]

    now = datetime.now().astimezone().isoformat(timespec="seconds")
    root = ET.Element(f"{{{NS}}}CourseData", {
        "version": "3.0",
        "iofVersion": "3.0",
        "createDateTime": now,
        "creator": f"Finch Orienteering Map Generator {ENGINE_VERSION}",
    })
    event = _el(root, "Event")
    _el(event, "Name", name)
    start_time = _el(event, "StartTime")
    _el(start_time, "Date", time.strftime("%Y-%m-%d"))

    rcd = _el(root, "RaceCourseData", raceNumber="1")
    map_el = _el(rcd, "Map")
    _el(map_el, "Scale", scale)

    for pt, cid, ctype in zip(seq, ids, types):
        lat, lon = proj.inverse(pt[0], pt[1])
        c = _el(rcd, "Control", type=ctype)
        _el(c, "Id", cid)
        _el(c, "Position", lng=f"{lon:.6f}", lat=f"{lat:.6f}")
        x_mm = (pt[0] + half_w) * 1000.0 / scale
        y_mm = (half_h - pt[1]) * 1000.0 / scale
        _el(c, "MapPosition", x=f"{x_mm:.1f}", y=f"{y_mm:.1f}",
            unit="mm")

    course = _el(rcd, "Course")
    _el(course, "Name", name)
    _el(course, "Length", round(total))
    _el(course, "Climb", round(climb))
    for i, (cid, ctype) in enumerate(zip(ids, types)):
        cc = _el(course, "CourseControl", type=ctype)
        _el(cc, "Control", cid)
        if i > 0:
            leg = math.dist(seq[i - 1][:2], seq[i][:2])
            _el(cc, "LegLength", round(leg))

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(out_path, encoding="UTF-8", xml_declaration=True)
    return str(out_path)
