// Filled in during the v1.18 i18n conversion (lib modules).
export const fragLib = {
  zh: {},
  en: {
    // versions.ts — diff labels, control names, setting-change labels
    "起点": "Start",
    "终点": "Finish",
    "检查点 {code}": "Control {code}",
    "＋{name}": "+{name}",
    "改 {name}": "Modified {name}",
    "－{name}": "-{name}",
    "图名": "Map name",
    "比例尺": "Scale",
    "纸张": "Paper",
    "等高距": "Contour interval",
    "磁偏角": "Declination",
    "版面": "Layout",
    "刷白": "Whiteout",
    "底图显示": "Base image visibility",
    "底图配准": "Base image alignment",
    "与当前内容相同": "Same as current content",
    "地物 +{added} －{removed} 改{modified}": "Features +{added} -{removed} edited {modified}",
    "检查点 +{added} －{removed} 改{modified}": "Controls +{added} -{removed} edited {modified}",
    "设置：{list}": "Settings: {list}",
    // fileIo.ts — open-file errors and field labels
    "未命名地图": "Untitled map",
    "打开失败：文件不是有效的 JSON 格式": "Failed to open: the file is not valid JSON",
    "打开失败：文件内容不是一张地图的数据": "Failed to open: the file does not contain map data",
    "打开失败：文件缺少地图名称": "Failed to open: the file is missing a map name",
    "打开失败：文件缺少地物数据（features）": "Failed to open: the file is missing feature data (features)",
    "打开失败：文件缺少检查点数据（controls）": "Failed to open: the file is missing control data (controls)",
    "打开失败：文件中的「{field}」不是数字": "Failed to open: \"{field}\" in the file is not a number",
    "打开失败：文件中的「{field}」格式不正确": "Failed to open: \"{field}\" in the file has an invalid format",
    "打开失败：文件中的底图数据格式不正确": "Failed to open: the base image data in the file has an invalid format",
    "打开失败：文件中的磁偏角超出范围（-180° ~ 180°）": "Failed to open: the declination in the file is out of range (-180° to 180°)",
    "版面布局": "Layout",
    "纸宽": "Paper width",
    "纸高": "Paper height",
    "底图透明度": "Base image opacity",
    "刷白笔迹": "Whiteout strokes",
    "实勘清单": "Survey checklist",
    // exportImage.ts / photos.ts — export + description-table strings
    "无法渲染地图": "Could not render the map",
    "浏览器不支持 Canvas": "Canvas is not supported by this browser",
    "导出失败": "Export failed",
    "路线 A": "Course A",
    "{count} 点": "{count} controls",
    "在画布上放置起点、检查点和终点后自动生成": "Place a start, controls and a finish on the canvas to generate this automatically",
    "○ - - - - ◎  导航至终点": "○ - - - - ◎  Navigate to the finish",
    "○ - - - - ◎  导航至终点 {dist} m": "○ - - - - ◎  Navigate to the finish, {dist} m",
    "读取文件失败": "Failed to read the file",
    "无法识别的图片": "Unrecognized image",
    // surveySend.ts — survey-package assembly errors
    "底图读取失败，无法组装实勘包": "Failed to load the base image; cannot assemble the survey package",
    "浏览器无法读取底图（canvas 不可用）": "The browser cannot read the base image (canvas unavailable)",
    "底图中未找到地图边框，无法组装实勘包": "No map frame found in the base image; cannot assemble the survey package",
    "底图边框识别异常，无法组装实勘包": "Map frame detection looks wrong; cannot assemble the survey package",
    "底图边框与范围比例不符，无法组装实勘包": "The map frame does not match the extent's aspect ratio; cannot assemble the survey package",
    "本图没有底图，无法组装实勘包": "This map has no base image; cannot assemble the survey package",
    // baseGen.ts — generate-payload validation errors
    "纬度不合理（应在 -90 到 90 之间）": "Latitude is out of range (must be between -90 and 90)",
    "经度不合理（应在 -180 到 180 之间）": "Longitude is out of range (must be between -180 and 180)",
    "比例尺不合理（分母应在 1000 到 30000 之间）": "Scale is out of range (denominator must be between 1000 and 30000)",
    "等高距不合理（应在 0 到 50 米之间）": "Contour interval is out of range (must be between 0 and 50 m)",
    "图式不合理": "Invalid map style",
    "范围大小不合理": "Invalid extent size",
    // iofDesc.ts — picker palette group titles
    "外形": "Appearance",
    "第二特征": "Second feature",
    // geo.ts — verdict-import validation errors (added centrally in v1.18)
    "文件不是合法 JSON": "The file is not valid JSON",
    "JSON 顶层必须是数组": "The JSON top level must be an array",
    "第 {n} 条": "Entry {n}",
    "{at}：不是对象，已跳过": "{at}: not an object — skipped",
    "{at}：缺 file（文件名），已跳过": "{at}: missing file (file name) — skipped",
    "{at}（{file}）：kind 必须是 vegetation/feature/road/control，已跳过":
      "{at} ({file}): kind must be vegetation/feature/road/control — skipped",
    // geometry.ts — boolean-op validation errors
    "面地物至少需要 3 个节点": "An area feature needs at least 3 nodes",
    "第一个面：{e}": "First area: {e}",
    "第二个面：{e}": "Second area: {e}",
    // survey-result import + photo error reasons (v1.20)
    "判读包格式不对：顶层必须是对象": "Not a result package: the top level must be an object",
    "不是判读包文件：应为 orimap-survey-result（收到的是 {kind}）":
      "Not a result package file: kind should be orimap-survey-result (got {kind})",
    "判读包属于地图「{a}」，当前打开的是「{b}」，已取消导入":
      "The result package belongs to map “{a}”, but the open map is “{b}” — import cancelled",
    "本图没有地理锚点（底图不是在第一站生成的），判读包里的地物无法落图，已取消导入":
      "This map has no geo anchor (its base was not generated at station 1), so the package's features cannot be placed — import cancelled",
    "判读包的锚点与本图相差约 {d} 米，不像是同一张图，已取消导入":
      "The package's anchor is about {d} m from this map's — probably not the same map; import cancelled",
    "本图锚点缺磁偏角数据，无法把判读包里的地物投影落图，已取消导入":
      "This map's anchor lacks declination data, so the package's features cannot be projected — import cancelled",
    "底图尺寸尚未就绪，稍等片刻再导入判读包": "The base image size is not ready yet — wait a moment and import again",
    "不是图片文件：{name}（请选择 JPG / PNG 照片）": "Not an image file: {name} (choose JPG / PNG photos)",
    "服务器返回错误（{status}）": "The server returned an error ({status})",
    "未知错误": "Unknown error",
  },
};
