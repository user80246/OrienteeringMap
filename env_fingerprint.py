# -*- coding: utf-8 -*-
"""运行环境指纹（发布后补强批乙3，2026-12-04）。

背景：v6.57 发布验收实测——库版本直接决定几何结果（shapely
2.0.6/GEOS 3.11 与 shapely 2.2/GEOS 3.13+ 在 QE 标准帧上出现阈值
翻转、判级格漂移与组织阶段病理卡顿，见发布报告「运行库版本下
限」段）。故每次生产运行在日志开头打印本指纹块，使任何一轮日志
都能自证其运行环境，并与随包 environment-lock.json（乙2）对账。

口径：
- 全部版本以运行时 API 查询为准，查不到的一律标 n/a，绝不造数。
- GDAL：引擎经 rasterio 读 GDAL，故优先 osgeo 绑定、缺失时用
  rasterio.__gdal_version__（rasterio 捆绑的 GDAL，即引擎实际
  使用的那一份）；两者皆无标 n/a。
- lockfile 哈希：本模块同目录 environment-lock.json 的 SHA-256，
  运行时现算（文件更新即自动跟随）；文件缺失标 n/a。
- 数据清单哈希／配置哈希：入口时点尚无当轮数据 manifest 口径、
  地区配置亦在图心解析后才套用，故标 n/a 并注明各自的明示位置
  （HRDEM 基线锁定行／地区配置命中行），不在此臆造聚合哈希。
- 本模块只做日志输出，不参与任何判级／几何行为。
"""
import hashlib
import platform
import sys
from pathlib import Path


def _q(fn):
    """运行时查询，失败返回 None（调用方标 n/a）。"""
    try:
        v = fn()
        return str(v) if v is not None else None
    except Exception:
        return None


def _shapely():
    import shapely
    return shapely.__version__


def _geos():
    import shapely
    return shapely.geos_version_string


def _numpy():
    import numpy
    return numpy.__version__


def _gdal():
    try:
        from osgeo import gdal
        return gdal.__version__
    except Exception:
        pass
    import rasterio
    return rasterio.__gdal_version__


def _proj():
    import pyproj
    return pyproj.__proj_version__


def _lockfile_sha256():
    p = Path(__file__).resolve().parent / "environment-lock.json"
    if not p.is_file():
        return None
    return hashlib.sha256(p.read_bytes()).hexdigest()


def collect_env_fingerprint():
    return {
        "python": _q(lambda: platform.python_version()),
        "shapely": _q(_shapely),
        "geos": _q(_geos),
        "numpy": _q(_numpy),
        "gdal": _q(_gdal),
        "proj": _q(_proj),
        "platform": _q(lambda: platform.platform()),
        "machine": _q(lambda: platform.machine()),
        "lockfile_sha256": _q(_lockfile_sha256),
        # 入口时点无当轮口径，见模块头注；恒为 None → 打印 n/a。
        "data_manifest_sha256": None,
        "config_sha256": None,
    }


def _v(x):
    return x if x else "n/a"


def print_env_fingerprint():
    fp = collect_env_fingerprint()
    plat = _v(fp["platform"])
    if fp["machine"]:
        plat = f"{plat} / {fp['machine']}"
    print("运行环境指纹（乙3）：")
    print(f"  Python：{_v(fp['python'])}")
    print(f"  Shapely：{_v(fp['shapely'])}")
    print(f"  GEOS：{_v(fp['geos'])}")
    print(f"  NumPy：{_v(fp['numpy'])}")
    print(f"  GDAL：{_v(fp['gdal'])}（引擎经 rasterio 使用）")
    print(f"  PROJ：{_v(fp['proj'])}")
    print(f"  平台/架构：{plat}")
    print(f"  lockfile 哈希（environment-lock.json SHA-256）："
          f"{_v(fp['lockfile_sha256'])}")
    print("  数据清单哈希：n/a（入口时尚无当轮数据 manifest 口径；"
          "HRDEM 基线由其锁定行单独明示）")
    print("  配置哈希：n/a（地区配置在图心解析后套用，命中与套用项"
          "由地区配置行单独明示）")
    sys.stdout.flush()
    return fp
