# City of Vancouver 正射影像 2022（7.5 cm）— 归档说明

状态：**未下载（2026-11-21 尝试，官方文件服务器对本机自动访问返回 Cloudflare 拦截）**。
本文件记录已查实的数据集事实、所需瓦片与官方 URL，供改走浏览器通道下载后补齐。

## 数据集（已核实）

- 门户数据集：**Orthophoto imagery 2022**，dataset_id `orthophoto-imagery-2022`
  - 门户页：https://opendata.vancouver.ca/explore/dataset/orthophoto-imagery-2022/
  - 元数据经门户 Explore API v2.1 取得（2026-11-21），数据集 modified 2024-05-08。
- 内容：2022 年航摄正射影像分幅瓦片，覆盖 City of Vancouver、UBC、UEL 及部分 Richmond/YVR，
  按市方 facet grid 分幅（全集 470 幅记录）。
- 拍摄时间：**2022-06-06 至 2022-07-01**；未做大气校正。
- 分辨率：**7.5 cm**（门户说明：自 2015 年起分辨率即 7.5 cm）——与任务标称一致。
- 坐标系：UTM NAD83 Zone 10（EPSG:26910）。
- 每幅记录字段：`name`（瓦片号）、`mrsid_url`、`ecw_url`、`geom`、`geo_point_2d`（瓦片中心）。
- 分发格式只有两种（均为 zip）：MrSID 与 ECW，无 GeoTIFF 直链。
  - URL 规则：`https://webtransfer.vancouver.ca/opendata/2022sid/<瓦片号>.zip`
    与 `https://webtransfer.vancouver.ca/opendata/2022ecw/<瓦片号>.zip`
- 瓦片网格：列以字母编号（…G、H、…、O、P…，中心经度间隔 0.011°≈803 m），
  行以数字编号（中心纬度间隔 0.0045°≈500 m）→ 单幅约 800×500 m。

## 所需瓦片（按 ±645 m 点云帧选定）

QE 帧（锚 49.24211, −123.11240；帧 ±645 m ⇒ lon −123.1213…−123.1035，lat 49.2363…49.2479）：

| 瓦片 | 中心 (lon, lat) | MrSID zip | ECW zip |
|---|---|---|---|
| O16 | −123.11674, 49.24726 | https://webtransfer.vancouver.ca/opendata/2022sid/O16.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/O16.zip |
| O17 | −123.11672, 49.24277 | https://webtransfer.vancouver.ca/opendata/2022sid/O17.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/O17.zip |
| O18 | −123.11671, 49.23827 | https://webtransfer.vancouver.ca/opendata/2022sid/O18.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/O18.zip |
| P16 | −123.10574, 49.24727 | https://webtransfer.vancouver.ca/opendata/2022sid/P16.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/P16.zip |
| P17 | −123.10573, 49.24278 | https://webtransfer.vancouver.ca/opendata/2022sid/P17.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/P17.zip |
| P18 | −123.10572, 49.23828 | https://webtransfer.vancouver.ca/opendata/2022sid/P18.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/P18.zip |

KEW 帧（锚 49.2518, −123.1999；±645 m ⇒ lon −123.2088…−123.1910，lat 49.2460…49.2576），同批可一并取：

| 瓦片 | 中心 (lon, lat) | MrSID zip | ECW zip |
|---|---|---|---|
| G14 | −123.20471, 49.25614 | https://webtransfer.vancouver.ca/opendata/2022sid/G14.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/G14.zip |
| G15 | −123.20469, 49.25164 | https://webtransfer.vancouver.ca/opendata/2022sid/G15.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/G15.zip |
| G16 | −123.20467, 49.24714 | https://webtransfer.vancouver.ca/opendata/2022sid/G16.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/G16.zip |
| H14 | −123.19371, 49.25616 | https://webtransfer.vancouver.ca/opendata/2022sid/H14.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/H14.zip |
| H15 | −123.19370, 49.25166 | https://webtransfer.vancouver.ca/opendata/2022sid/H15.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/H15.zip |
| H16 | −123.19368, 49.24716 | https://webtransfer.vancouver.ca/opendata/2022sid/H16.zip | https://webtransfer.vancouver.ca/opendata/2022ecw/H16.zip |

（南侧 O19/P19 中心纬度 49.2338，覆盖至 lat 49.2360 一线以南，不覆盖 ±645 m 帧，未列入。）

## 下载受阻记录（2026-11-21）

- `webtransfer.vancouver.ca` 对本机（VM 出口）的请求返回 **HTTP 403**，
  响应页为 Cloudflare「Attention Required!」机器人校验页（HEAD 与 GET 均同）。
  门户 API（opendata.vancouver.ca）本身可正常访问，数据集与 URL 均已核实无误。
- 因 403 无法取得各 zip 的 Content-Length，**总字节数未实测**。
  按规格估算：单幅 800×500 m @7.5 cm ≈ 71 Mpx，MrSID/ECW 压缩后预计每幅数十 MB 级，
  12 幅合计预计数百 MB 级（远低于 2 GB 上限）——此为估算，非实测。
- 未尝试任何绕过手段，未使用非官方源。

## 后续取数通道（备选）

1. 用真实浏览器会话（可过 Cloudflare 校验）逐个下载上表 zip 后放入本目录；
2. 沿用 2022 LiDAR 当年的到手通道（人工下载后经共享/Drive 转入本机，
   见 test-output/lowband2022/download_report_from_share.json 的先例）。

## 解码注意（下载后必读）

- 本机 venv（rasterio 1.5.2 所带 GDAL）**没有 MrSID / ECW / JP2ECW 驱动**，
  下载后无法直接用现有 venv 打开校验或供引擎读取；
  需另备带相应驱动的 GDAL 工具链把瓦片转成 GeoTIFF 后再归档使用。
- 下载完成后应在此补记：每瓦片实际字节数、解压后文件名、实测尺寸/分辨率/CRS 校验结果。
