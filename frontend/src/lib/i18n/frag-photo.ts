// i18n fragment for PhotoPanel (station 2: field photos / photo verdicts).
// Keys are the exact Chinese source strings; zh mode returns the key itself.
export const fragPhoto = {
  zh: {},
  en: {
    // header + intro
    "现场照片修图": "Field photo editing",
    "导入带 GPS 的现场照片：有地理锚点的图会自动落位（林下 GPS 有 5–15 米误差，图上拖动标记修正）；逐张判读后一键应用成植被面、地物、道路等级或起点/终点/检查点。":
      "Import field photos with GPS: on maps with a geo anchor they are placed automatically (GPS under canopy is 5–15 m off — drag the marker on the map to correct it). Interpret each photo, then apply it in one click as a vegetation area, a feature, a road grade, or a start / finish / control.",
    // import buttons + toasts
    "导入照片": "Import photos",
    "判读": "Verdicts",
    "导入判读结果 JSON（按文件名预填）": "Import verdict-result JSON (pre-fills by filename)",
    "已导入 {total} 张照片：{gps} 张按 GPS 落位": "{total} photos imported: {gps} placed by GPS",
    "已导入 {total} 张照片：{gps} 张按 GPS 落位，{unlocated} 张未定位":
      "{total} photos imported: {gps} placed by GPS, {unlocated} unplaced",
    "已导入 {n} 张照片（未定位，在下方列表逐张落位）":
      "{n} photos imported (unplaced — place them one by one in the list below)",
    "{n} 张照片的 GPS 在本地图范围之外，已放进未定位列表":
      "{n} photos' GPS falls outside this map's area — moved to the unplaced list",
    "有照片是 iPhone 的 HEIC 格式：读不出 GPS，也可能显示不出来——请在相机设置里改「兼容性」拍摄，或先导出为 JPEG 再导入":
      "Some photos are in iPhone HEIC format: their GPS can't be read and they may not display — set the camera to “Most Compatible”, or export as JPEG before importing",
    "{n} 张照片导入失败": "{n} photos failed to import",
    "判读结果已预填 {n} 张照片": "Verdict results pre-filled for {n} photos",
    "判读文件里没有与已导入照片同名的条目": "The verdict file has no entries matching imported photo filenames",
    "判读文件读取失败": "Failed to read the verdict file",
    "照片已删除": "Photo deleted",
    "照片记录已移除，但文件删除失败": "Photo record removed, but the file could not be deleted",
    // send survey package
    "发送实勘文件": "Send survey file",
    "发送实勘文件失败": "Failed to send the survey file",
    "把本图的实勘包（底图 + 实勘清单）发到手机：在手机浏览器打开提示的地址下载，再导入「实勘助手」":
      "Send this map's survey package (base map + survey checklist) to your phone: open the address shown in the phone browser to download it, then import it into “Survey Assistant”",
    "发送实勘文件不可用：本图没有地理锚点（底图不是在第一站生成的，如导入的成品图）——只有第一站生成的图才能发送实勘包到手机。":
      "Send survey file unavailable: this map has no geo anchor (its base map was not generated at Station 1, e.g. an imported finished map) — only maps generated at Station 1 can send a survey package to a phone.",
    "发送实勘文件不可用：本图的实勘清单未保存（清单自本地版 v1.16 起随底图生成一起保存）——在第一站重新生成一次底图后即可发送。":
      "Send survey file unavailable: this map's survey checklist was not saved (checklists have been saved together with base-map generation since local v1.16) — regenerate the base map once at Station 1 to enable sending.",
    "用手机扫下面的二维码（或在手机浏览器打开地址）下载本图的实勘包；下载完成后，在手机的「实勘助手」里导入该文件即可开始实勘。":
      "Scan the QR code below with your phone (or open the address in the phone browser) to download this map's survey package. Once downloaded, import the file in “Survey Assistant” on the phone to start the survey.",
    "已发送 — 手机已下载实勘包。": "Sent — the phone has downloaded the survey package.",
    "手机扫码打开 — 地址固定不变，每次发送都是这个地址":
      "Scan with your phone to open — the address is fixed and is the same for every send",
    "等待手机打开地址下载…（手机需与电脑在同一网络，且 Tailscale 已连接）":
      "Waiting for the phone to open the address and download… (the phone must be on the same network as the computer, with Tailscale connected)",
    "完成": "Done",
    "取消": "Cancel",
    // anchor notes
    "本图没有地理锚点（底图不是在第一站生成的）：照片不会自动落位，导入后在列表里点「放到图中央」，再在图上把标记拖到正确位置。":
      "This map has no geo anchor (its base map was not generated at Station 1): photos won't be placed automatically. After importing, click “Place at map centre” in the list, then drag the marker to the right position on the map.",
    "本图锚点缺磁偏角数据，照片不会自动落位（落位需手动，见上）。":
      "This map's anchor lacks magnetic declination data, so photos won't be placed automatically (place them manually, see above).",
    // photo list
    "照片": "Photo",
    "GPS 落位": "Placed by GPS",
    "手动落位": "Placed manually",
    "未定位": "Unplaced",
    " · 已应用": " · Applied",
    " · 已判读": " · Interpreted",
    "还没有导入照片。实勘时用手机拍照（开定位），回来在这里导入。":
      "No photos imported yet. Take photos on your phone during the survey (with location on), then import them here.",
    // photo detail / meta
    "点击放大": "Click to enlarge",
    "无 GPS 坐标": "No GPS coordinates",
    " · 朝向 {deg}°": " · Heading {deg}°",
    "拍摄 {time}": "Taken {time}",
    "无拍摄时间": "No capture time",
    "图上位置 {x}, {y}（GPS 投影，可拖动修正）": "Map position {x}, {y} (GPS projection — drag to correct)",
    "图上位置 {x}, {y}（手动落位）": "Map position {x}, {y} (placed manually)",
    "尚未落位": "Not placed yet",
    "已应用": "Applied",
    "已应用：{name}": "Applied: {name}",
    "已应用：检查点 {code}": "Applied: Control {code}",
    "已应用：起点 ▲": "Applied: Start ▲",
    "已应用：终点 ◎": "Applied: Finish ◎",
    "删除这张照片": "Delete this photo",
    "放到图中央（再到图上拖到正确位置）": "Place at map centre (then drag it to the right position on the map)",
    // verdict kinds
    "判读类型": "Verdict type",
    "植被": "Vegetation",
    "地物": "Feature",
    "道路": "Road",
    "设点": "Control",
    // vegetation verdict
    "植被等级": "Vegetation grade",
    "选择等级…": "Select grade…",
    "灌木高度（判读依据）": "Shrub height (basis for the verdict)",
    "未记录": "Not recorded",
    "生成面半径（图上单位，5 = 1 mm）": "Generated area radius (map units, 5 = 1 mm)",
    "已生成植被面（{name}），可在图上继续改形": "Vegetation area created ({name}) — you can keep reshaping it on the map",
    // feature verdict
    "地物类型": "Feature type",
    "选择地物…": "Select feature…",
    "大小": "Size",
    "点符号按 ISOM 标准尺寸绘制，大小档记入判读；建筑物按大小档生成方形草稿，可继续改形。":
      "Point symbols are drawn at standard ISOM size; the size band is recorded in the verdict. Buildings generate a square draft by size band that you can keep reshaping.",
    "已添加地物（{name}）": "Feature added ({name})",
    // road verdict
    "道路宽窄": "Road width",
    "照片落位后，应用会改离它最近的一条道路线。":
      "Once the photo is placed, applying will change the road line nearest to it.",
    "将改最近的道路：{name}（距照片约 {mm} mm）": "Will change the nearest road: {name} (about {mm} mm from the photo)",
    "照片附近 12 mm 内没有道路线地物——先在图上画出这条路，再应用。":
      "No road line feature within 12 mm of the photo — draw this road on the map first, then apply.",
    "照片附近 12 mm 内没有道路线地物——请先在图上把这条路画出来，再应用道路判读":
      "No road line feature within 12 mm of the photo — draw this road on the map first, then apply the road verdict",
    "已把最近的道路改为「{name}」": "Nearest road changed to “{name}”",
    // control verdict
    "这个位置是": "This position is a",
    "设点用途": "Point purpose",
    "检查点编号（可空，第三站可补）": "Control code (optional — can be added at Station 3)",
    "留空自动编号": "Leave blank for auto-numbering",
    "应用后写入本图的检查点数据（与第三站「线路设计」同一套）：第三站能直接改编号、补说明表、连线。起点/终点已有时，应用会把它移到照片位置。":
      "Applying writes to this map's control data (the same set as Station 3 “Course design”): at Station 3 you can edit codes, fill in the description table and connect the course. If a start/finish already exists, applying moves it to the photo position.",
    "已设检查点（到第三站「线路设计」里可以改编号、补说明表）":
      "Control set (edit its code and complete the description table at Station 3 “Course design”)",
    "已设起点 ▲": "Start ▲ set",
    "已把起点 ▲移到照片位置": "Start ▲ moved to the photo position",
    "已设终点 ◎": "Finish ◎ set",
    "已把终点 ◎移到照片位置": "Finish ◎ moved to the photo position",
    // note + apply
    "备注": "Note",
    "现场备注，如：倒木旁的大石，约 1.2 米高": "Field note, e.g. large rock beside a fallen tree, about 1.2 m high",
    "已应用到地图": "Applied to map",
    "先落位再应用": "Place it first, then apply",
    "应用到地图": "Apply to map",
    // lightbox
    "关闭大图": "Close enlarged view",
    // survey-result package import + whiteout brush + items status (v1.20)
    "{file}：{reason}": "{file}: {reason}",
    "另有 {n} 张同样失败": "{n} more failed the same way",
    "导入判读包": "Import result package",
    "导入手机「实勘助手」导出的判读包：判读结论、新增地物、区域和照片一次落图":
      "Import the result package exported by the phone survey app: verdicts, added features, areas and photos land on the map in one go",
    "判读包导入结果": "Result package import",
    "判读结论：落图 {a} 项，跳过 {b} 项": "Verdicts: {a} applied, {b} skipped",
    "新增地物：{a} 个（其中线状端点 {e} 个，已按点落图，待在图上连成线），重复 {d} 个，跳过 {s} 个":
      "Added features: {a} created ({e} of them line endpoints, placed as points — join them into lines on the map), {d} duplicates, {s} skipped",
    "新增区域：{a} 个，重复 {d} 个，跳过 {s} 个": "Added areas: {a} created, {d} duplicates, {s} skipped",
    "照片：导入 {a} 张，已有同位置照片跳过 {b} 张，失败 {c} 张":
      "Photos: {a} imported, {b} skipped (same position already imported), {c} failed",
    "判读包已导入：判读 {v} 项、地物 {f} 个、区域 {a} 个、照片 {p} 张":
      "Result package imported: {v} verdicts, {f} features, {a} areas, {p} photos",
    "判读包导入失败": "Result package import failed",
    "图白刷（擦除底图错线）": "Whiteout brush (erase wrong base lines)",
    "开始刷白": "Start whiteout",
    "刷白中…点此退出": "Whitening… click to exit",
    "在中间图上按住拖动刷白，松手即成一笔；Esc 退出刷白。刷白只盖底图，之后在原处描对的线即可。":
      "Press and drag on the map to whiten; releasing commits the stroke. Esc exits. Whiteout only covers the base image — draw the correct line over it afterwards.",
    "实勘清单判读状态": "Survey checklist verdicts",
    "已判读 {done} / 共 {total} 项": "{done} of {total} items judged",
    "未判读": "Not judged",
  },
};
