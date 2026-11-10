# OrienteeringMap 仓库审计（Finch，2026-11-09）

对象：`user80246/OrienteeringMap`（main 分支，Emergent 导出源码），本地副本即本目录。
方法：逐文件读源码，与此前对线上预览版的亲手实测逐项对照。GitHub 全程只读，未推送任何内容。

## 一、结构与技术栈

- **前端** `frontend/`：Vite 8 + React 19 + TypeScript + Tailwind 4 + shadcn/ui（@base-ui），react-router 7，TanStack Query。`lucide-react`/`recharts` 被 vite.config 的 alias 换成本地垫片（Emergent 沙箱惯例）。页面：Landing / Longin（登录）/ Register / Dashboard / Editor。
- **后端** `backend/`：FastAPI + MongoDB（Motor 异步驱动），httpOnly 会话 Cookie 鉴权（passlib+bcrypt），地图 CRUD + 复制 + 底图上传接口齐全，带 pytest 骨架与 seed.py（演示账号 + 示例图）。依赖文件名为 `repuirements.txt`（拼写错误，见「意外发现」）。
- **数据模型**：Map{ 名称、描述、比例尺、纸宽高、**contour_interval**、base_image、base_opacity、base_visible、features[]、controls[] }；Feature{ symbol、points[]、text }；Control{ kind、x、y、code、c–h }。
- tests/ 是 Playwright E2E 骨架（只有 fixtures/helpers.ts，无实际用例）；根目录 README.md、TEMPLATE.md 是 Emergent 模板文档，不是本应用的说明。

## 二、逐项审计

| 功能 | 判定 | 代码依据与说明 |
|---|---|---|
| 符号库 | **与宣传不符** | `frontend/src/lib/symbols.ts`：SYMBOLS 共 26 条，但含 1 条「文字注记」，**真正的 ISOM 地图符号是 25 个**（101/102/103/112/116、201/204/208/210、301/303/305/308、401/403/406/408/410、501/502/505/506/511/516/521），与实测一致。着陆页两处写「26 个 ISOM 符号」（Landing.tsx），是把注记算了进去。 |
| 符号画法 | **半成品（简化近似）** | `MapSheet.tsx` 的 SVG 渲染：点符号是近似字形（小丘=棕点、石块=黑点、石块群=实心三角、水坑=蓝色三角）；陡崖 201 只有粗黑线、**没有下坡齿线**；电力线只在节点处画圆点当杆塔；围栏用点线模拟齿。面符号较好：沼泽、石质地用了真 SVG 图案填充。等高线等线/面走 Catmull-Rom 平滑（pathD），所以「平滑」是渲染层自动做的、无开关。颜色是自调的简化色板（文件头注释自称 Simplified ISOM），路线紫用 #D9148C 偏品红。**能用、像样，但不是规范级符号。** |
| 路线设计 | **完整** | `lib/course.ts`：起→点→终顺序、线段按符号半径自动断开、距离实时计算、`nextControlCode` = max(30,…)+1（首码 31、自动续号，与实测 31→36 一致）；B 列代码可在 Inspector 手改（31–999）。**全程无爬升字段**（模型、界面、计算都没有）。 |
| 说明表 | **完整（文字版）** | `DescriptionSheet.tsx` + Inspector 下拉：A–H 八列齐全，表头含图名/路线长度/点数，末行导航至终点距离，行可点选、可上下移调序。词库在 symbols.ts：C 列 11 项、**D 列 32 项、E 列 8 项、G 列 13 项**、H 列 4 项，F 列为自由文本（填尺寸）。注意：表内是**中文文字**而非 IOF 图形符号，是简化实现。线上实测时 G 列菜单与仓库这 13 项不完全一样（线上更偏方位词），说明**线上部署版与仓库代码已有细微出入**。 |
| SVG 导出 | **完整（真矢量）** | `lib/exportlmage.ts`：把图纸 SVG DOM 序列化导出，导出的就是矢量本体；导出用的是隐藏的静态图纸（printSvgRef），不是编辑画布截图，这点做得对。 |
| PNG 导出 | **完整** | 同文件：SVG 栅格化，2 px/单位 ≈ 254 dpi，白底。 |
| PDF 导出 | **缺失** | 导出菜单只有 PNG / SVG（Editor.tsx），无 PDF 代码。 |
| 打印 | **半成品** | 有专门的打印区（静态图 + 说明表分页，编辑界面 print:hidden）并调 `window.print()`；但 `index.css` 里**没有任何 @page / @media print 规则**，纸张大小、边距全靠浏览器默认——这解释了实测时打印体验的异常。 |
| 自动保存 | **完整** | Editor.tsx：改动后 1.2 秒防抖 PUT 全量保存到后端，四态指示（已保存/待保存/保存中/失败）+ 未保存时关页警告。与实测一致。 |
| 底图描绘 | **半成品** | 上传链完整：前端压成最长边 2400px 的 JPEG data URL 存进 Mongo（上限 12MB 校验）。Inspector 底图页有**真透明度滑杆**（0–100%）和显示开关（实测时没注意到，是因为滑杆要上传后才出现）。但底图在渲染时**永远铺满整张图纸**（MapSheet 的 image 拉满 width/height），**没有位置/大小/配准校准**——着陆页与底图页文案说的「调整位置与大小」做不到，这是与宣传不符的一条。 |
| 等高距 | **半成品（藏得深）** | 字段在数据模型和后端都在（默认 5，后端 MapCreate.contour_interval=5）；图纸标题栏会显示它；**编辑器「地图设置」里其实有等高距数字输入框**（Inspector，0–50 米）——实测时没找到是因为它藏在未选中任何对象时的设置面板里。但**新建地图对话框没有这个字段**，新建的图一律默认 5 米。 |
| 两张示例图不一致 | **与宣传不符（已定位根源）** | 仓库里有**两份示例数据**：前端 `lib/sample.ts`（等高距 2.5，喂着陆页大图，所以着陆页写 2.5 m）与后端 `lib/sample_map.py`（走默认 5 m，seed 进演示账号，所以编辑器里是 5 m）。同一张「镜湖公园」两个等高距，是数据源重复且漂移。 |
| 纸外绘图 | **缺失校验** | Editor.tsx 里坐标没有任何钳制（clamp 只用于缩放），点可以放到图纸外且无提示，与实测一致。 |
| 图层 / 吸附 | **缺失** | 无图层面板；地物只有 z 序（符号定义里的固定层级）。吸附没有。顶点拖动编辑有（选中后可拖节点）。 |
| 演示账号 | **完整** | seed.py + 登录页「体验演示账号」一键填充。注意：仓库里是 **demo@omap.cn / demo1234**，线上预览自动填的是 demo@orimap.app——部署实例与仓库又有一处出入。 |

## 三、差距清单（按用户可见影响排序）

1. **三处导入路径对不上文件名，本机（大小写敏感系统）根本构建不了**：`App.tsx` 引 `@/pages/Login`、`@/components/RequireAuth`，实文件是 `Longin.tsx`、`RepuireAuth.tsx`；`Editor.tsx`（及 Register.tsx 经 Login）引 `@/lib/exportImage`，实文件是 `exportlmage.ts`。Emergent 环境能跑说明其构建对大小写不敏感，但源码一离平台就断。**这是接手后第一件要修的事**（改文件名或改导入，二选一）。
2. **底图不能配准**：只能铺满全图 + 调透明度；描图时底图与图纸对不齐就全盘皆错。需要位置/缩放（至少两点配准或拖拽缩放）才算把「底图描绘」做完。
3. **打印无版式控制**：缺 @page 规则（纸张、边距、横竖），打印出来什么样全看浏览器默认。
4. **导出缺 PDF**，且导出时不能选比例/纸张/DPI（PNG 固定 ≈254 dpi）。
5. **新建地图缺等高距字段**（后端和模型都支持，只差对话框一个输入框）；顺手把两份示例数据合一，消除 2.5/5 m 漂移。
6. **符号规范度**：陡崖齿线、石块群点阵等仍是近似画法；符号数 25 个常用符号之外，ISOM 常用集还缺一批（如 104 地界线类、118 特殊地物、土坑 111、道路交叉的画法等）——是否补到着陆页文案的口径，需要定一个目标数。
7. **纸外绘图无提示/无钳制**；**无爬升统计**（定向说明表惯例有爬升量，现模型里没有高程概念，要加需先定义每个点的爬升口径，属于新功能而非补完）。
8. **说明表是文字版而非 IOF 图形符号版**——若目标是对标正式说明表，这是最大的一块规范差距；若定位是中文教学/训练图，现状可用，应在文案里说清。

## 四、构建验证

- **未完成验证**：`npm install` 先被权限确认拦住，获批后实际跑了一次并**失败**——npm（10.9.4）自身崩在依赖解析阶段（`Cannot read properties of null (reading 'edgesOut')`，INSTALL_EXIT=1），依赖没装上，`npm run build` 随之以 `tsc: not found` 退出。该项目是按 yarn 备的（仓库只有 yarn.lock，且 package.json 带 yarn 风格的 `resolutions` 字段，npm 会忽略它）——**离平台复现应先用 yarn**；本机无 yarn，故构建仍记为未验证，且多了一条实测：npm 路线在此环境直接走不通。
- **静态预判**：即使依赖装上，按第 1 条的三处路径错误，Vite/tsc 在本机（Linux、大小写敏感）解析 `@/pages/Login` 等导入时会直接报模块找不到——与 Emergent 线上能运行并不矛盾（其平台构建不敏感）。修掉第 1 条后应重跑 install + build 复核。
- 后端未启动验证（按约定不拉 MongoDB）；其入口为 `backend/server.py`（FastAPI，`uvicorn server:app`），依赖见 `backend/repuirements.txt`，运行需 `.env` 提供 MONGO_URL / DB_NAME（仓库无 .env，属预期）。

## 五、意外发现

- **搭建代理的拼写错误四连**：`Longin.tsx`（Login）、`RepuireAuth.tsx`（RequireAuth）、`exportlmage.ts`（exportImage）、`repuirements.txt`（requirements）——后者若按标准 `pip install -r requirements.txt` 部署会直接找不到文件。
- **后端依赖注水**：repuirements.txt 里有 boto3、pandas、openpyxl、jq、emergentintegrations 等与本应用无关的模板包袱，代码里未见引用。
- **模板文件未清理**：根目录 TEMPLATE.md（20 KB）、README.md 是 Emergent 模板原文；`frontend/public/` 的 favicon 等文件只有 35–47 字节，是占位空壳。
- **代码里没有 TODO/FIXME**：未完成的部分没有任何注释标记，全是「静默缺失」——这解释了为什么额度断掉时没人看得出做到哪了；差距只能靠这种逐项审计找。
- 底图存的是整张 JPEG data URL 进 Mongo 文档（单图上限 12 MB 字符）——小规模自用没问题，图一多 Mongo 文档膨胀会先出问题，属于知道即可的隐患。
- 磁北线画的是蓝色竖线、间距 30 mm（MapSheet 硬编码）——与 ISOM 惯例方向一致，顺带记录。

## 六、本地副本说明

- 位置：`~/workspace/OrienteeringMap-repo/`，81 个文件，路径与仓库一致。
- 跳过未取：`frontend/yarn.lock`（176 KB 锁文件，审计不需要）、`frontend/public/` 下 .png/.ico 图标（35–47 字节占位文件）；`tests/yarn.lock` 很小（1.3 KB）已一并取回。仓库本身没有 node_modules / dist，无其他大文件。

## 附：Phase A 修复记录（2026-11-10，本地，未推送）

差距清单第 1 条已在本地副本修复，构建已离平台跑通：

- **重命名 4 个文件**（文件内导出名原本就正确，全树引用均已是正确拼写，故无内容改动）：`frontend/src/pages/Longin.tsx` → `Login.tsx`；`frontend/src/components/RepuireAuth.tsx` → `RequireAuth.tsx`；`frontend/src/lib/exportlmage.ts` → `exportImage.ts`；`backend/repuirements.txt` → `requirements.txt`。脚本化复查全部 import 路径大小写：修复前 4 处 NOT-FOUND（即此 3 个前端文件），修复后 0 处。
- **工具链**：`frontend/yarn.lock` 已从 GitHub 补取回（176,284 字节，lockfile v1，SHA 与仓库一致）。本机 yarn 缺失，以 `npm i -g yarn@1.22.22` 装入。
- **环境坑（如实记录）**：本 VM 的 yarn 1 在 Node 24 下无法经出口代理完成 tarball 抓取（TLS 反复 aborted；curl 与 Node fetch 同代理均正常，属 yarn 1 与新 Node 的网络层不兼容）。改走离线路线：按 yarn.lock 的 resolved URL 用 curl 全量下载 539 个 tarball 至仓库外镜像目录（~/yarn-mirror），逐个按 lockfile 的 sha512/sha1 校验全过；注意 /tmp 是 512 MB tmpfs，镜像须放 home 目录。scoped 包在离线镜像中需另存 `@scope-文件名` 别名（177 个）。临时 `.yarnrc` 指向镜像完成 `yarn install --offline --frozen-lockfile`（43.8 s 成功），装后已删除 .yarnrc，仓库树未留构建辅助文件。node_modules/ 与 dist/ 由 .gitignore 覆盖。
- **构建结果：通过。** `yarn build`（= `tsc -b && vite build`）一次通过，tsc 零类型错误，vite 6452 模块打包成功（5.88 s）。唯一警告：主 JS chunk 636.92 kB 超过 500 kB 的代码分割建议线 —— 性能建议、既有状态，与本次修复无关。未发现与 phase A 无关的既有类型错误。
- **冒烟测试：通过。** vite dev server（端口 5199）根页面返回 HTTP 200 完整 HTML，测后已关闭。
- 结论：差距清单第 1 条可关闭；第 5 条（新建地图等高距字段 + 两份示例数据合一）代码位置明确（Inspector 已有 contour_interval 输入、新建对话框缺字段、前端 lib/sample.ts 与后端 lib/sample_map.py 两份示例），可直接进入 phase B。以上改动尚未推送 GitHub，等审批走分支 → PR。

## 附：Phase B 修复记录（2026-11-10，本地，未推送）

差距清单第 5 条已在本地副本完成，构建保持绿：

- **新建地图对话框补等高距字段**（`frontend/src/pages/Dashboard.tsx`，唯一改动文件）：新增 `contourInterval` 状态（默认 "5"）；对话框名称行改为「名称 + 等高距（米）」两列，等高距为 number 输入（min 0.5 / max 50 / step 0.5，与 Inspector 的地图设置输入完全一致，`data-testid="create-map-contour-input"`）；`submitCreate` 把 `contour_interval` 传入创建请求（越界或为空时回退 5）。前端 `MapCreate` 类型与后端 `MapCreate.contour_interval`（default 5，gt=0，le=50）原本就支持此字段，无需改类型与后端。
- **两份示例数据合一**（`frontend/src/lib/sample.ts` 单侧对齐后端，后端为唯一真源）：逐字段比对共发现 3 处漂移，前端全部向后端看齐——① 等高距 2.5 → **5**；② 图名「镜湖公园短距离」→「示例 · 镜湖公园短距离」（与 `routers/maps.py` 的 `create_sample_map()` 默认名一致，该函数在注册与 seed 时都会给每个新用户建这张示例图）；③ 33 号控制点缺 F 列尺寸：前端 `ctl()` 助手补 `f` 参数，该点补上 `f="1.5m"`（后端原本就有，与此前编辑器实测的说明表一致）。文件头注释已改写，注明真源在后端（几何 `backend/lib/sample_map.py` + `create_sample_map()` 的名称/比例尺/纸张/等高距），须保持同步。
- **等高距取 5 的依据**：后端模型默认、seed/注册建图、线上编辑器图纸标题栏均为 5 m；示例的等高线只是示意曲线（无高程标注、无任何按 2.5 m 绘制的证据），2.5 仅存在于前端 sample.ts 一处，判定为漂移副本。SAMPLE_MAP 的其他消费者（Landing 大图与说明表、AuthShell 登录页预览）都直接读该文件，一并自动对齐。
- **核对结果**：脚本逐项解析两份数据比对——28 个地物（符号/点列/文字）与 7 个控制点（kind/坐标/代码/c–h 八列）现已全等；共用几何算得路线长 2699 m = 2.70 km、检查点 5 个、终点导航段 242 m，与着陆页和演示账号显示值一致。全树 grep 无 `contour_interval: 2.5`、「等高距 2.5」等残留。
- **构建结果：通过。** `yarn build`（tsc -b && vite build）一次通过，tsc 零错误；唯一警告仍是 Phase A 记录过的主 chunk 636.92 kB 代码分割建议（既有状态）。
- 结论：差距清单第 5 条可关闭。本 phase 改动文件共 2 个（Dashboard.tsx、sample.ts），未推送 GitHub，连同 Phase A 一并等额度恢复后走分支 → PR。

## Phase C（2026-11-10，差距清单第 3、4、7 条，本地完成，未推送）

- **第 3 条 · 打印版式**（`frontend/src/index.css` + `Editor.tsx` 打印区）：index.css 新增 `@media print` 段——html/body 零边距、`print-color-adjust: exact` 全局保色、打印区 svg 满宽、`.print-sheet-page` / `.print-desc-page` 防断页（说明表另有 break-before）。@page 尺寸不写死在 CSS 里，由 Editor.tsx 在打印区旁注入 `<style>` 按本地图生成 `@page { size: {width/5}mm {height/5}mm; margin: 0 }`（纸张即该图的 A4/A3 尺寸与方向），图纸以 100% 宽度印出即真实比例。产物已核对：构建后的 CSS/JS 中可见 print 规则与 `@page { size:` 注入代码。
- **第 4 条 · PDF 导出**（新增 `frontend/src/lib/pdf.ts`；`exportImage.ts` 加 `exportPdf`；`Editor.tsx` 导出菜单加「PDF 文档（打印版）」，`data-testid="export-pdf-btn"`）。路线选择（如实记录）：离线镜像中**没有** jspdf/svg2pdf.js（镜像只含 lockfile 内 539 个包），无法离线加依赖——走手写 PDF 路线。且矢量路线对本应用有硬伤：jsPDF 标准字体无中文字形，图名与边注的中文会丢；浏览器光栅化用真实字体，中文保真。故实现为 **300 dpi 光栅 PDF**：第 1 页 = 图纸 SVG 光栅化为 JPEG、按真实纸面尺寸满页嵌入；第 2 页 = 说明表按 DescriptionSheet 同内容同版式用 Canvas 绘制（A–H 八列、起点三角、终点导航行，数据源与屏幕版共用 course.ts）后同纸嵌入。`pdf.ts` 是无 DOM 依赖的手写 PDF 1.4 写入器（JPEG/DCTDecode 直嵌、MediaBox 按 mm 精确换算 pt、xref 偏移实测构建）。**验证**：Node 直跑 buildPdf 生成 2 页样例 PDF（70,750 字节），pdfinfo 确认 Pages=2、Page size=595.28×841.89 pt（精确 A4），pdftoppm 渲染两页目检图像位置/尺寸正确。浏览器内的光栅化与 Canvas 说明表绘制未在本机实跑（无 headless 浏览器可用），靠 tsc 构建绿 + 与既有 PNG 导出共用 serialize/Image/Canvas 路径推定；PNG/SVG 导出代码未动。代价：PDF 为光栅而非矢量，放大看有像素感（300 dpi 下 A4 约 2480×3508，打印足够）；要矢量请走打印路径（第 3 条）或 SVG 导出。
- **第 7 条 · 纸外钳制**（仅 `Editor.tsx`）：新增 `clampPt()`。落点入口全覆盖——`addControl`（含已有起/终点的重定位）、`addFeature`（点/文字/成品地物统一在此钳制，`finishDraft` 的成品也经此路）、逐点绘制的落点、自由绘制的追加点、顶点拖动（`clampPt` 目标点）、整体拖动（按对象包围盒钳制增量，拖到边停住不变形，`last` 只按实际生效的增量推进）。**存量越界数据的选择：渲染不动**——MapLayers 本就有 clipPath 按纸面裁剪，打开旧图不会崩、也不会被静默改写；只有当用户拖动该对象时才会被包围盒钳制带回纸内。Inspector 无坐标数字输入，无需改。
- **构建结果：通过。** `yarn build`（tsc -b && vite build）一次通过，tsc 零错误；唯一警告仍是主 chunk 大小代码分割建议（既有状态，本次后 643.34 kB）。
- 结论：差距清单第 3、4、7 条可关闭。改动文件：`src/index.css`、`src/pages/Editor.tsx`、`src/lib/exportImage.ts`，新增 `src/lib/pdf.ts`。至此差距清单仅剩第 2 条（底图配准）、第 6 条（符号规范化）、第 8 条（说明表图形化）未动。

## Phase D（2026-11-10，差距清单第 2 条 · 底图配准，本地完成，未推送）

- **数据模型**：新增 `BaseTransform { dx, dy, scale }`（图纸坐标单位）。后端 `backend/models/maps.py`：`MapCreate` / `MapUpdate` / `MapOut` 三处均带 `Field(default_factory=BaseTransform)` 恒等默认——旧 Mongo 文档（无此字段）经 `MapOut(**doc)` 自动补恒等、旧客户端不传此字段也不受影响；`_new_doc` 经 `body.model_dump()` 自动带上，无需改路由。`scale` 约束 `gt=0, le=20`。前端 `frontend/src/lib/types.ts` 同步镜像（`BaseTransform` + `IDENTITY_BASE_TRANSFORM`；`MapDoc`/`MapUpdate` 必填、`SheetData` 可选）。
- **变换语义（锚点定版）**：底图先保持原有全图 meet 铺满（scale=1、dx=dy=0 时与旧渲染逐像素一致，`baseImageTransform` 恒等时不输出 transform 属性），再施加 **T(dx, dy) ∘ S(绕图纸中心缩放)**（`MapSheet.tsx` 的 `baseImageTransform()`，变换加在 `<image>` 外层 `<g>` 上）。平移是最外层 ⇒ 指针在图纸坐标的增量恒等于 dx/dy 增量，编辑器拖拽与渲染共用同一公式。变换位于 `MapLayers` 内，编辑画布、打印区、PNG/SVG/PDF 导出自动一致生效。
- **UI**（`pages/Editor.tsx` + `components/editor/Inspector.tsx`）：Inspector 底图页在透明度/显示开关下新增「位置与大小」区——① 「调整位置（拖动底图）」开关按钮（`base-adjust-toggle`）：开启后 Editor 进入 baseAdjust 模式，左键拖拽画布直接移动底图（新增 `Act` 模式 `base`，经 `apply(..., false)` 走同一防抖自动保存路径，与透明度同级、不进撤销栈），描绘/选择暂停，中键/空格平移仍可用，Esc 或再点按钮退出，光标变 `move`，底部提示条切换为调整模式文案，画布上叠加底图实际渲染矩形的虚线框 + 四角柄 + 「底图（拖动移动）」标签（帧矩形由底图自然尺寸算 meet 拟合后施加同一变换得到，与渲染严格一致）；② 缩放滑杆 20%–300% 带百分比读数（`base-scale-slider`）；③ 偏移读数以 mm 显示（dx/dy ÷ U_PER_MM）；④ 「重置（铺满图纸）」按钮恢复恒等并退出调整模式。更换底图时自动把旧图配准重置为恒等，避免串图。底图页首段文案已改为与实际功能一致（「可调整透明度、位置与大小」）。
- **验证**：`yarn build`（tsc -b && vite build）一次通过，tsc 零错误；唯一警告仍是主 chunk 大小建议（既有状态，本次后 647.34 kB）。后端全部 py 文件 `py_compile` 通过；另以临时 venv（pydantic 2.14.3）直构模型实测六项全过：默认值恒等、旧文档缺字段加载为恒等、旧客户端 PUT 缺字段得恒等、带值 update→doc→MapOut 往返无损、MapCreate 默认恒等、scale=0 被拒。**未实跑**：无 Mongo/FastAPI 活服务、无浏览器，拖拽与滑杆的真机交互未验（靠公式与渲染共用同一变换 + tsc 保证）；底图自然尺寸未加载完成前调整框不显示（图片本身照常渲染）。
- **保真边界（如实）**：只支持平移 + 等比缩放，**无旋转、无两点/多点配准**——扫描图若有倾斜或非均匀变形仍对不齐，需要逐点配准时属下一档功能；缩放锚点固定为图纸中心，不能改锚。
- 改动文件：`backend/models/maps.py`、`frontend/src/lib/types.ts`、`frontend/src/components/MapSheet.tsx`、`frontend/src/pages/Editor.tsx`、`frontend/src/components/editor/Inspector.tsx`。结论：差距清单第 2 条可关闭；仅剩第 6 条（符号规范化）、第 8 条（说明表图形化）未动。

## Phase E（2026-11-10，差距清单第 8 条 · 说明表图形化，本地完成，未推送）

- **数据接入**：共用包 `~/workspace/orienteering-map/shared/iof-description-symbols/symbols.json`（201 符号，Purple Pen 数据）生成裁剪版 `frontend/src/lib/iof-symbols.ts`（170 KB；只留 en + name_zh_cn、去 texts[]/replacement_id）——不用 JSON 而用 .ts 数据模块：文件头可写完整 BSD 署名与来源/再生成说明（JSON 写不了注释），且工具脚本可直接导入。坐标原样保留（200 盒、y-up）。
- **渲染**：新增 `lib/iofGeometry.ts`（纯函数，笔画→SVG 路径：disc/circle 圆弧、polyline/polygon、polybezier 按 GDI+ 1+3k 点列转 C 曲线；y 在此翻转）+ `components/IofSymbol.tsx`（按 id 渲染内联 SVG，viewBox 缩放，打印清晰）。实测抓到并修了一个真 bug：圆弧曾用大写 A 传相对增量，首版验证图里圆点成缺口怪形、终点行大弧溢出——改绝对端点半圆弧后与共用包已验证预览逐项一致。
- **词表映射**：新增 `lib/iofVocab.ts`（纯数据）+ `lib/iofDesc.ts`（按 id 索引、重复 id 取 2018 版：1.10 土丘、11.7 弯处；查不到不静默）。覆盖率（选项数）：C 11/11、D 28/32、E 8/8、G 8/13、H 4/4，合计 59/68。文字回退（无图形对应、图形模式下原样显示文字、绝不空格）：D 的山顶/小路尽头/围栏转角/墙角；G 的内角/外角/尖端/中部/尽头（IOF 的角/端/尖符号必带方向，无方向的泛称无对应符号）。判断性映射已在 iofVocab.ts 注释中逐条说明（土丘→1.10、小丘→1.9、石块与巨石同→2.4、空地→4.1、道路交叉→10.1、电线杆→5.6）。
- **表格**：`DescriptionSheet.tsx` 加图形/文字开关（`lib/descMode.ts` 模块级 store，检查面板、着陆页预览、隐藏打印区共用同一状态，默认图形；开关本身 print:hidden）。图形模式：A 序号、B 代码不变，C–H 显示居中符号，F 恒文字尺寸，起点行 A 格用 start 三角符号，终点行用 14.1 指示行 + 文字距离；表格下加一行 BSD 署名小字。文字模式渲染与改前一致。**PDF 导出第 2 页保留文字模式**（exportImage.ts 的 Canvas 镜像表未画图形符号，已在 descriptionJpeg 上方加注释明示；浏览器打印走组件本身、跟随开关）。
- **验证**：`yarn build`（tsc -b && vite build）通过，tsc 零错误（主 chunk 警告为既有状态，本次后 730.06 kB，增量即符号数据）。可视化验证脚本 `frontend/scripts/prove-desc-table.mts`（node 直跑，复用真实 symbols/iofVocab/iofGeometry/sample/course 代码）：覆盖率与全部样本断言通过（1·31 土丘→1.10〔2018 版〕/北侧→11.1N；2·32 →1.10/11.11 顶部；3·33 巨石→2.4、F 文字 1.5m、东侧→11.1E；4·34 →2.4/11.1W；5·35 水坑→3.3、G 空）；产物 /tmp/sample-desc-pictorial.svg 经 cairosvg 光栅化为 PNG 后逐格目检：符号居中、方向正确（N 圆点在上、E 在右、W 在左）、终点 14.1 指示线完整、无错格无空缺。未实跑浏览器内交互（本机无 headless 浏览器），靠 tsc + 同数据同代码的离线渲染推定。
- 改动文件：`frontend/src/components/DescriptionSheet.tsx`、`frontend/src/lib/exportImage.ts`（仅注释）；新增 `frontend/src/lib/iof-symbols.ts`、`frontend/src/lib/iofVocab.ts`、`frontend/src/lib/iofDesc.ts`、`frontend/src/lib/iofGeometry.ts`、`frontend/src/lib/descMode.ts`、`frontend/src/components/IofSymbol.tsx`、`frontend/scripts/prove-desc-table.mts`。结论：差距清单第 8 条可关闭；仅剩第 6 条（地图符号规范化，与说明表符号是两回事）未动。

## Phase F（2026-11-10，差距清单第 6 条 · 地图符号规范化，本地完成，未推送）

25 个 ISOM **地图**符号（symbols.ts / MapSheet.tsx 渲染，与 Phase E 的说明表图形符号是两套东西）的几何按 ISOM 2017-2 量级规范化（图面单位 5 = 1 mm）。符号清单、数据模型、配色未动（仅建筑填充由 #3A3A3A 改为规范的纯黑实心）。

- **新增沿线齿线引擎** `ticksPathD(pts, spacing, len)`（MapSheet.tsx 导出）：按弧长等距布齿、首齿在半间距处、齿向行进方向右侧（制图员按需画线向使齿落下坡/内侧，ISOM 惯例）；`nextAt` 单调推进，结构上不可能出现齿往回喷的老 bug。带单测断言（东行 100 单位线恰 10 齿、齿尖坐标、北行侧向、退化输入）。
- **201 陡崖**：主线 0.38→0.30 mm，新增下坡齿（长 0.6 mm、距 1.0 mm、宽 0.16 mm）——此前完全无齿。
- **516 围栏**：删去「粗点线模拟齿」的凑数画法，改真倒刺（长 0.5 mm、距 1.5 mm、线 0.14 mm）。
- **511 电力线**：线宽 0.10→0.14 mm（此前细到几乎看不见，只剩节点圆点），杆塔圆点（Ø 0.72 mm，节点处）保留。
- **点符号**：112 小丘改棕色实心椭圆（≈0.95×0.8 mm，此前棕圆点）；116 小凹地改 0.14 mm 棕色碗形弧、宽 ≈1.05 mm（此前 0.22 mm 粗弧偏大）；204 石块定为 Ø 0.8 mm 黑圆；208 石块群由单个 1.44 mm 大三角改为 5 个 ≈0.65 mm 小三角多向簇（跨 ≈1.8 mm）；303 水坑蓝三角定型 ≈1.0 mm 宽。
- **线宽/虚线层级校准**：103 辅助等高线虚线 1.5/0.25 mm；505 车行道虚线 3.0/0.4 mm、宽 0.32 mm；506 小径虚线 1.2/0.3 mm、宽 0.25 mm，与 505 的层级拉开；305 小溪 0.18 mm；101/102 等高线 0.14/0.25 mm 原已合规，未动；502 公路黑边+棕黄填心的双线画法保留。
- **面符号**：301 湖泊黑轮廓 0.18→0.14 mm；308 沼泽蓝横线间距 1.0→0.7 mm、线 0.14 mm；210 石质地点阵改 Ø 0.3 mm 点、交错网格 ≈1.3 mm（此前点偏大偏稀）；401/403/406/408/410 植被分级填充与 501 铺装面原已合规，未动；521 建筑改纯黑实心填充（ISOM 规范形）。
- **验证**：`yarn build` 绿（tsc 零错误）。新增 `scripts/prove-symbols.test.tsx` + `scripts/proof.vitest.config.mts`：经应用自身 MapStatic 渲染含全部 25 符号的证明图（proof-symbols.svg/png），逐格目检——陡崖齿均匀单侧无喷齿、围栏倒刺、电力线连续、点符号形态、虚线层级、点阵/沼泽纹理均符合预期。
- **诚实保留**：齿/倒刺一律落在行进方向右侧，下坡侧靠画线方向决定（数据模型无下坡信息，与 OCAD 同理）；208 石块群是「点位簇字形」而非按面积铺三角阵（该符号在本应用是 point 类，要改面积铺阵需先改数据模型，属扩符号决策范围）；面符号的闭合平滑外鼓是既有 Catmull-Rom 行为，非本条范围。
- 改动文件：`frontend/src/components/MapSheet.tsx`、`frontend/src/lib/symbols.ts`（仅文件头注释）；新增 `frontend/scripts/prove-symbols.test.tsx`、`frontend/scripts/proof.vitest.config.mts`、`frontend/scripts/proof-symbols.svg`、`frontend/scripts/proof-symbols.png`。结论：差距清单第 6 条可关闭——**差距清单八条全部处理完毕**。未推送 GitHub，等额度恢复后连同 A–E 走分支 → PR。

## Phase G（2026-11-10，紫笔式符号选择器 · 说明表点格选符号，本地完成，未推送）

Lijian 实拍 Purple Pen 提出：建立检查点说明要「点单元格 → 弹该栏符号盘 → 点选符号」，而非只在文字下拉里选词。本阶段把编辑入口从词表下拉换成符号选择器，符号全集直接来自 Phase E 已接入的 IOF 符号数据（iof-symbols.ts），标准按 2018/2024（重复编号取 2018 版，与既有渲染规则一致）。

- **数据模型**：Control 新增五个可选字段（后端 `backend/models/maps.py`：`c_sym/d_sym/e_sym/g_sym/h_sym: Optional[str] = None`；前端 `lib/types.ts` 同名镜像、可选）。None = 按词表文字推导（旧行为），旧 Mongo 文档、旧客户端、示例数据全不受影响；F 栏是自由文本尺寸，无符号字段。自动保存走整图 PUT，字段随 controls 原样往返——后端模型实测 9 项全过（默认值、带值往返无损、MapUpdate 接受、MapOut 回吐、旧文档缺字段回 None、清除序列化为 null）。
- **渲染优先级（全局统一）**：`lib/iofDesc.ts` 新增 `cellSymbolId()` / `cellTextValue()`——图形模式：显式符号 id ＞ 词表映射 ＞ 文字（显式 id 失效时回落到词表映射，绝不空格）；文字模式：词表文字，无词表文字但有符号 id 时显示该符号的中文名（数据自带 name_zh_cn）。DescriptionSheet（检查面板、着陆页预览、打印区共用）与 PDF 第 2 页文字表（exportImage 的 Canvas 镜像，改走同一解析函数）全部接入。
- **选择器 UI**：新增 `components/editor/DescSymbolField.tsx`，Inspector 中选中检查点后的 C/D/E/G/H 五个 OptionSelect 下拉全部替换（OptionSelect 组件随之删除；testId 沿用 control-desc-c/d/e/g/h）。字段按钮显示当前符号图 + 名称；点开是锚定该字段的 Popover 符号盘：8 列滚动网格，每格 = 图形 + 中文名（悬停看编号），当前选中高亮，首行有「清除（空）」。F 栏保留文本输入（紫笔同样是填尺寸）。
- **写回规则**：选符号同时写两处——符号 id 必写；词表文字写「双胞胎」词（该符号在词表映射中的对应词，如 2.4→巨石〔与石块共用 2.4，取映射表首个〕、8.2→浅）；无双胞胎时词表文字写符号中文名（如 2.10→壕沟）。这样文字模式与 PDF 文字页永远与图形一致，不会出现图形有、文字空的假数据。
- **符号盘构成（数据实测后定版）**：C = kind C 11 格；D = kind D 73 格（74 条目中 1.10 有 2004/2018 两版，只出 2018 一格）；E = 两组——「外形」kind E 11 格（8.x 外形词：低矮/浅/深/长满植被/开阔/石质/沼泽/沙质/针叶/阔叶/倒塌，它本来就是独立小集）+「第二特征」整套 kind D 73 格（IOF 惯例 E 栏可放第二个特征物，紫笔同）；G = kind G 72 格（平铺滚动）；H = kind H 仅 4 格（12.1–12.4，与 Lijian 照片里紫笔 H 盘的急救十字/补给杯/驻守人员一一对应）。**kind @ 的 6 个符号不进 H 盘**——实测其内容是 all_controls/course_length/number_controls/basic_combo（和）等表头与组合标注，是表格家具而非「其他特征」；kind A 的 start 与 14.x 导航符号同样不进任何盘。
- **验证**：`npm run build`（tsc -b && vite build，本机 yarn 本体缺失、用 npm 跑同一脚本）通过、tsc 零错误（chunk 大小警告为既有状态，本次后 744.04 kB）。新增 `scripts/prove-desc-picker.test.tsx`（vitest，与 Phase F 同 harness）14 项全过：符号盘构成逐栏断言、写回双胞胎规则、样本路线全格回归（无 sym 字段时解析结果与 Phase E 逐格一致）、优先级（d_sym=2.10 压过词表 巨石→2.4；仅存符号时文字回落中文名；失效 id 回落词表）、以及**真实组件**渲染断言（DescriptionSheet 图形模式第 3 行 D 格含 iof-symbol-2.10 且不含 2.4、文字模式第 3 行含「巨石」第 4 行含「壕沟」；DescSymbolField 按钮面显示 2.10 图形 + 壕沟）。旧 `prove-desc-table.mts` 复跑全过。证明图 /tmp/sample-desc-picker.{svg,png}（样本表图形+文字双版：第 3、4 行 D 格均为壕沟形 2.10，其余行与 Phase E 一致，终点 14.1 行完整）与 /tmp/palette-d.{svg,png}（D 盘 73 格，2.10 高亮）已逐格目检。
- **诚实边界**：① 离线 cairosvg 无中文字体，证明 PNG 里中文名呈豆腐块——文字内容已由组件断言逐字验证，浏览器用真实字体不受影响；② 符号盘的弹出交互（Popover 开合/点选）未在真浏览器实跑（本机无 headless 浏览器），靠 tsc + SSR 渲染 + 同数据证明图推定；③ G 盘的 11.7 弯处：数据里它有 kind G 的 2004 条目与 kind F 的 2018 条目两份，盘面与渲染统一经 getIofSymbol 取 2018 几何，与词表路径一致；④ 选择器只替换了 Inspector 的逐点编辑入口，DescriptionSheet 本身仍是点行选中 → 到属性页编辑（与紫笔点格直编的差别在交互层级，未在本阶段改动）。
- 改动文件：`backend/models/maps.py`、`frontend/src/lib/types.ts`、`frontend/src/lib/iofDesc.ts`、`frontend/src/lib/exportImage.ts`、`frontend/src/components/DescriptionSheet.tsx`、`frontend/src/components/editor/Inspector.tsx`；新增 `frontend/src/components/editor/DescSymbolField.tsx`、`frontend/scripts/prove-desc-picker.test.tsx`。词表（symbols.ts 的 DESC_* 与 iofVocab.ts）保留为写回双胞胎与旧数据解析的依据，未删。至此差距清单八条 + Phase G 全部本地完成，未推送 GitHub（等审批卡）。

## Phase H（2026-11-10，流水线四工位 + 成品图版面，本地完成，未推送）

Lijian 在设想图上逐条批改定版后批准开工：四工位流水线（制作地图→实勘修图→线路设计→版面设计）、可跳步随时出图、面板让位于地图、说明表紧凑纯符号。本阶段按定版规格实现，原 Phase A–G 行为与数据兼容不回退。

- **工位壳（H1）**：新增 `components/editor/StationStepper.tsx`——顶栏居中四工位步进器：节点串在轨道上、衔接段品红虚线流动动画（station-dash-flow）+ 箭头、走过打 ✓ 变深、当前工位品红 #D9148C 高亮带呼吸光圈、待行空心；窄屏（<lg）只显编号节点。工位状态为 Editor 会话级 useState，**自由跳转无锁定**（定版规则：流水线只表推荐顺序）；顶栏原「打印」按钮改名「打印出图」且常驻——任一工位可达。切工位时清 draft、退出底图调整。工位 1 面 = Inspector 内底图面板（Phase D 配准控件原样：拖动调整/缩放滑杆/偏移读数/重置，数据与行为未动）+ 地图设置（比例尺/等高距/备注 + **新增纸张选择** PAPERS 四种，改纸面只改宽高、地物不动、超界裁剪，testid map-paper-select）。
- **面板密度（定版规格 3/4）**：右栏 Inspector w-80 → **228px**、内边距 p-4→p-3、检查点符号字段改单列；左栏 SymbolPalette 改双变体（survey 208px / course 176px，行高收紧）；DescriptionSheet compact 行高 28px → **19px**（符号高 14、字号 10px），全尺寸打印版不变。Inspector 原「属性/底图/说明表」三页签取消，改为按工位组装（工位 1 底图+设置、工位 2 属性/实勘总览、工位 3 说明表/检查点字段），testid 尽量保留（inspector-tab-* 随页签取消而消失，E2E 无实际用例、已记录）。
- **实勘修图面（H2）**：SymbolPalette survey 变体按实勘思维分组（SURVEY_GROUPS：路径类/人工物类/水体类/植被地貌类/注记，全 32 条符号恰好各入一组，证明脚本断言）；右栏空选择时为实勘总览（分组计数 + 全部地物清单点选）。**可添加要素审计**（对照野外常补要素）：原有已覆盖——小径/车行道/公路、围栏、建筑物、电力线（杆塔节点即杆）、巨石（204）/石块群（208）、小丘、水坑/湖泊/小溪/沼泽、植被五级与边界（416 见下）、等高线族、陡崖、凹地、石质地、铺装面、文字注记；**缺口补齐 6 个新符号**（渲染在 MapSheet，ISOM 风格近似已在代码注释与符号证明图注明）：石墙 513（实线 0.18mm，与围栏倒刺区分）、高塔 535（三角+横杆）、**石标/纪念碑 526（空心三角+中心点——Lijian 点名的人工标志物点符号）**、人工标志物 530（×）、泉/水井 309（蓝环+下垂尾，ISOM 无独立水井点符号、以泉符号兼代）、植被边界 416（绿点线：零长虚线+圆头）。符号总数 25→31（着陆页两处「26」文案同步改 31）。**仍缺（如实）**：土坎 105/土坑 111、桥梁（ISOM 本无独立符号、由道路跨水系画法表达）、界线 104——非实勘高频项，未补；杆无独立点符号（电力线节点代之）。
- **面符号绘制专项核实（Lijian 2026-11-10 亲自追加的验收点，逐符号核）**：十个面符号（401/403/406/408/410/301/308/210/501/521）逐项核实——① 数据层：十者 kind 均为 "area"（symbols.ts 逐条核对）；② 绘制机制：Editor 的 draft/finishDraft 完全按 def.kind 分流、**无逐符号分叉**——逐点模式每次 pointerdown 追加钳制后顶点、Enter/双击 finishDraft；自由手绘 pointermove 超 6px 屏幕距离转 freehand 逐点采样、pointerup 自动 finishDraft；finishDraft 的去重（容差 2/k，双击第二击的重复点正好被吸收）与面符号最低 3 点守卫对十者一致生效；③ 渲染闭合：FeatureShape 面分支一律 pathD(closed=true)，草稿预览即显闭合填充；④ 填充完整：8 者 AREA_STYLE 色填、沼泽/石质地走 MapDefs 图案，均无缺失（501/521 不在 SMOOTH 是刻意保留直角、闭合不受影响）。为使核实可证明，把 finishDraft 的去重/最低点数提成纯函数 `cleanDraftPoints`/`draftMinPoints`（lib/course.ts，行为不变）并写断言：逐点多边形（含双击重复点）与 24 点自由手绘环均存活、2 点面草图被守卫拦下；十个面符号各以「5 顶点多边形 + 24 点手绘环」经真实 MapStatic 渲染，断言闭合路径（Z）与各自填充/图案齐全——全过。**结论：十个面符号两种画法均可任意形状绘制且闭合正常，无一需修复。** 唯一交互锐角（与线符号共有、非面符号缺陷）：逐点时单击若漂移 >6px 会转入自由手绘并在松手时完成——这是既定的「单击逐点/按住拖动」模型，提示条有说明。
- **线路设计面（H3）**：左栏 course 变体（选择/平移 + 起点/检查点/终点）；右栏默认紧凑图形说明表（19px 行高、纯符号口径与 Phase E/G 一致），点选检查点换入 Phase G 符号选择器字段（单列紧凑排布），「返回」回说明表。功能无回退。
- **版面设计面（H4）**：数据模型——后端 `models/maps.py` 新增 `MapLayout`（event_name/organizer/sponsors[]/show_desc/event_info{show,meeting_point,start_interval,closing_time,safety}）与 `SponsorMark`（name/logo data URL/x,y 中心分数/scale/aspect），挂 MapCreate/MapUpdate/MapOut 全部 `Field(default_factory=...)` 默认，兼容做法同 BaseTransform；前端 types.ts 镜像 + `layoutOf()`/`hasLayoutContent()`；Editor toUpdate 携带 layout、整图 PUT 往返。**后端实测 23 项全过**（默认值、带值往返无损、旧文档缺字段回默认、旧客户端 PUT 缺字段回默认、赞助商越界值被拒）。渲染——MapSheet 新增 `LayoutLayer`（showLayout 时取代 Marginalia）：赛事名居中压顶 + 比例尺/标准行、指北针右上、**图上说明表 DescTableSvg**（SVG 原生绘制，复用 Phase G 的 cellSymbolId/cellTextValue 同一解析口径，D/G/H 纯符号、F 尺寸文字、无符号者文字回退；栏宽 A24/B30/C24/D30/E20/F30/G26/H20 单位、行高 23）置右栏、赛事信息块在其下（16 字/行折行）、比例尺条左下、底沿主办（左）/赞助名称行（右）、徽标按存储位置自由摆（高 = 纸高 5.5%×scale、宽 = 高×aspect）。工位 4 界面——画布换 `LayoutPreview`（真实纸面比例，徽标为 HTML 覆盖层、几何与 SVG 打印公式同源，拖动经同一 apply/自动保存、每次拖动一条历史；SVG 侧 hideSponsorLogos 防双重渲染），右栏 `LayoutPanel` 264px（赛事名/主办/说明表开关/赞助增删改 + 徽标上传（fileToDataUrl 800px 上限、上传时测 aspect）与大小滑杆/赛事信息四字段/打印口径说明）。**打印/PDF 规则**：版面已配置（hasLayoutContent）时打印走成品图；show_desc 时说明表在图上、浏览器打印跳过第 2 页、PDF 导出改为单页（exportPdf 同步改，避免文字版第 2 页与图上图形表重复）；未配置或关图上说明表时保持旧行为（图纸 + 第 2 页说明表）。
- **验证**：`npm run build` 绿（tsc 零错误；主 chunk 753.88 kB 警告为既有状态）。新增 `scripts/prove-phase-h.test.tsx` 10 项全过（步进器四工位状态与无 disabled 门禁、实勘分组全覆盖、面符号绘制专项、layout 模型助手、成品图合成断言〔赛事名/图形说明表含 2.4/赛事信息/主办/赞助行/徽标 image〕、无 showLayout 时版面元素不出现、说明表高度与行高计划一致、预览覆盖层几何与打印公式一致 + 面板打印口径文案）；回归复跑全过——prove-desc-table ALL CHECKS PASSED、prove-symbols 2 项、prove-desc-picker 14 项（合计 vitest 26/26）。证明图 `scripts/proof-layout.svg/png` 目检：说明表网格/符号格/终点行、赛事信息块位置、徽标落位、比例尺、指北针均正确；`scripts/proof-symbols.svg/png` 已含 31 符号，新字形逐个目检成形（416 绿点线、513 实线与 516 倒刺可区分、526/530/535/309 均可辨）。后端 py_compile 通过 + pydantic 直测 23/23。
- **诚实边界**：① 无 headless 浏览器——工位切换点击、徽标拖动、符号盘等交互未真机实跑，靠 tsc + SSR 断言（步进器/面板/预览覆盖层均为真实组件 SSR）+ 同数据渲染推定；② cairosvg 证明图里中文呈豆腐块（离线无中文字体，已知问题），且 cairosvg 不支持 paint-order，带白色描边晕的文字（赛事名/部署名等）在栅格图上被自身晕色洗淡近乎不可见——SVG 标记经断言逐项核实、浏览器（Chrome/Safari/Firefox 均支持 paint-order）渲染正常，此为证明工具的局限而非版式缺陷；③ 新符号字形为 ISOM 风格近似（526 石标加了中心点以便小尺寸下与 535 区分、309 以泉兼水井、535 加横杆），已在代码注释逐条注明；④ 赛事信息按字符数折行（CJK ≈1em 估算），混排拉丁词可能提前折行，属可接受近似；⑤ 徽标经 fileToDataUrl 压成 JPEG（透明底变白底——与纸面同色，视觉无碍）；⑥ 工位状态不落盘（会话级），刷新页面回工位 1，版面数据本身随图保存不受影响。
- 改动文件：`backend/models/maps.py`、`frontend/src/lib/types.ts`、`frontend/src/lib/symbols.ts`、`frontend/src/lib/course.ts`、`frontend/src/lib/exportImage.ts`、`frontend/src/components/MapSheet.tsx`、`frontend/src/components/DescriptionSheet.tsx`、`frontend/src/components/editor/StationStepper.tsx`（新）、`frontend/src/components/editor/LayoutPanel.tsx`（新）、`frontend/src/components/editor/LayoutPreview.tsx`（新）、`frontend/src/components/editor/Inspector.tsx`、`frontend/src/components/editor/SymbolPalette.tsx`、`frontend/src/pages/Editor.tsx`、`frontend/src/pages/Landing.tsx`、`frontend/src/index.css`；新增证明 `frontend/scripts/prove-phase-h.test.tsx`、`frontend/scripts/proof-layout.svg`、`frontend/scripts/proof-layout.png`（proof-symbols.svg/png 随符号集扩充已再生成）。至此 Phase H 完成，未推送 GitHub（等审批卡）。

## Phase I（2026-11-10，刷白修边 · 版面设计工位，本地完成，未推送）

需求在开工当天三易其稿，均发生在推送之前，**最终交付形态以第三稿为准**：① 初稿为「多边形切割地图边缘」（工位 3 线路设计）；② Lijian 改定工位归属为**工位 4 版面设计**（理由：修剪与版面是一件事，涂白区正好贴徽标——Seymour 样本左下角 GVOC 徽标即此用法），AUDIT 在此注明这次工位变更；③ 随即否决多边形方案（原话：「最好用刷子直接刷白，不要用线切割成白色，这样边缘太难看了」「多点切也会产生锯齿状，不好看」），改定为**刷子刷白**。先行写就的多边形实现（clip_polygon 模型/MapSheet 裁切/绘制覆盖层/lib/clip.ts）已全部撤除，不留两套。

- **数据模型**：后端 `models/maps.py` 新增 `WhiteoutStroke{points: list[tuple[float,float]], radius: float = 26}`，MapCreate/MapUpdate/MapOut 挂 `whiteout_strokes: list = []`；前端 types.ts 镜像 + `whiteoutStrokesOf()`（缺字段回 []、丢弃空笔迹）。旧文档/旧客户端完全兼容（同 BaseTransform/Layout 做法），整图 PUT 自动保存往返。后端 pydantic 直测 6/6（默认 []、往返无损、旧客户端缺字段、旧文档缺字段、清除序列化为 []）。
- **工具（工位 4，名「刷白修边」）**：LayoutPanel 第一节（面板顺序见 Phase J）：「开始刷白/退出刷白」开关、笔尖滑杆（半径 4–90 图纸单位，读数换算直径 mm，下标小/中/大三档）、状态行「已刷 N 笔」+「撤销上一笔」+「全部清除」。绘制在 LayoutPreview 覆盖层：按住拖动落笔，采样间距 ~2 单位，进行中的笔迹用与存储完全相同的平滑白路径实时呈现，光标圈即笔尖真实 footprint；松手经 apply/自动保存落盘；Esc 退出。**恢复手段只有撤销上一笔/全部清除，不做恢复笔（橡皮擦）**——按需求口径如实记录。
- **渲染顺序（核心口径）**：MapLayers 内绘制顺序定死——底图/地物/注记/北向线/线路等全部地图内容 → **刷白笔迹层**（data-testid whiteout-layer）→ 版面要素（LayoutLayer 家具层在裁切组之外渲染，永远在刷白之上：赛事名/说明表/徽标绝不能被刷掉，刷白腾出的角落正是贴徽标处）。四个工位共用 MapLayers，刷白是地图状态、处处一致；屏幕、版面预览、打印（Phase C @page 管线）、PNG/SVG/PDF 导出同一顺序。笔迹渲染 = `pathD` 的 Catmull-Rom 平滑模式 + 白色 + round cap/join + 线宽 2×radius，单点笔迹为圆头 dab（circle）——连续顺滑笔触带，禁止折线锯齿与圆点串。
- **证明**：新增 `scripts/prove-phase-i.test.tsx` 10/10——模型助手、平滑路径断言（d 含贝塞尔 C 命令、round cap/join、线宽=2r、单点 dab）、绘制顺序下标断言（course-layer ＜ whiteout-layer ＜ layout-title-block/layout-sponsor）、无笔迹时无刷白层（旧图不变）、面板控件与顺序、预览继承刷白 + 徽标覆盖层 + 拖放手柄几何、拖后位置在打印同源几何中生效、默认值与 Phase H 一致；`scripts/prove-phase-i-pixels.py` 像素断言 5/5（专用 400×300 夹具：带外开阔地黄色完好、正弦笔迹带中心线全程纯白连续、带上检查点被刷掉、带外检查点保持品红、**压在笔迹正中的赞助徽标仍为品红可见**）。`scripts/proof-whiteout.png` 目检（UBC 校园赛示例图 + 五笔）：右上绿色块被刷出平滑凹弧边界、无直线切割感无锯齿，左下道路被圆头截断，徽标坐在涂白角上，比例尺/说明表/赛事信息完好压于上层。
- **诚实边界**：① 刷子拖动交互未在真浏览器实跑（本机无可用 headless 浏览器，同前几期），靠 tsc + SSR + 同渲染函数推定——进行中笔迹与存储笔迹共用 pathD，所见即所得是构造保证而非实测；② 刷白不进 Ctrl+Z 历史（与 layout/base_transform 同例，专用「撤销上一笔」替代）；③ 笔尖滑杆为连续调节，三档（小/中/大）是刻度标注而非三段开关。
- 改动文件：`backend/models/maps.py`、`frontend/src/lib/types.ts`、`frontend/src/components/MapSheet.tsx`、`frontend/src/components/editor/LayoutPanel.tsx`、`frontend/src/components/editor/LayoutPreview.tsx`、`frontend/src/pages/Editor.tsx`；新增 `frontend/scripts/prove-phase-i.test.tsx`、`frontend/scripts/prove-phase-i-pixels.py`、`frontend/scripts/proof-whiteout.svg/png`、`frontend/scripts/proof-whiteout-fixture.svg/png`。未推送 GitHub。

## Phase J（2026-11-10，收尾验收 · 四工位对批准版面稿逐项核对 + 版面要素可拖放，本地完成，未推送）

验收基准 = 已批准设计决定（设想图最终版 + Phase H 规格 + 本日追加：面板工作流顺序 13:53、版面要素全面可拖放 13:54、输入生成/拖放定位流程口径 13:57）。逐项结果：

| # | 验收项 | 结果 | 证据/说明 |
|---|---|---|---|
| ① | 顶栏四工位流水线（编号站点+流动虚线箭头、完成 ✓ 变暗、当前品红脉冲、可自由跳步、打印出图常驻） | ✓ | StationStepper 四站名与顺序正确（制作地图→实勘修图→线路设计→版面设计）；prove-phase-j 断言 station=3 时 data-state = done/done/current/todo、含 station-node-pulse 与 station-flow-line、**无任何 disabled**；「打印出图」在 Editor 顶栏常驻（代码核实，非工位内容） |
| ② | 制作地图面 = 配准 + 图面设定（比例/等高距/备注）+ 纸张选择 | ✓ | Inspector 工位 1：底图面板（上传/透明度/显示/拖动配准/缩放滑杆/偏移读数/重置）+ 地图设置（map-scale-select / map-paper-select / map-contour-input / map-description-input），prove-phase-j 逐 testid 断言 |
| ③ | 实勘修图面 = 左栏实勘五分类、31 符号齐全；右栏未选中时实勘总览 | ✓ | SURVEY_GROUPS = 路径类/人工物类/水体类/植被地貌类/注记，与规格同名；程序化计数：分组 codes 32 个互不重复 = SYMBOLS 全集（31 地图符号 + 注记），无缺无重；Inspector 工位 2 空选择 = survey-panel（分组计数 + 全部地物清单） |
| ④ | 线路设计面 = 紧凑线路变体 + 右侧 19px 图形说明表（D/G/H 纯符号、Phase G 点选） | ✓ | course 变体仅线路工具；DescriptionSheet compact 单元格 h-[19px]，prove-phase-j 断言行高类名 + 表内图形符号 SVG ≥10 个；点选检查点进入 Phase G 符号选择器（Phase G 证明 14 项持续复跑通过） |
| ⑤ | 版面设计面 = 版面要素 + 赞助徽标可拖放 + Phase I 刷白与预览实时呈现；面板顺序按工作流（先刷白修边，再排版放徽标放名）；说明表/标题块可拖放、右栏输入实时生成 | ✓（一处口径见下） | LayoutPanel 自上而下：①刷白修边（开关/笔尖/撤销/清除）②赛事名称、主办单位、赛事信息 ③赞助徽标 ④说明表开关 + 打印口径注记，prove-phase-j 断言 testid 顺序；徽标拖放范围 = 整张图纸（含涂白区，分数坐标不变）；刷白在预览实时呈现（Phase I 证明）。**可拖放版面要素（本期新增）**：layout 加 `desc_pos`/`title_pos`（LayoutPos{x,y} 图纸分数，后端 Optional 默认 None、前端镜像 + DEFAULT_LAYOUT null）——desc_pos = 说明表左上角、title_pos = 标题块中心锚点，null = 图四默认构图、旧文档与 Phase H 输出逐像素一致；LayoutPreview 新增标题块/说明表拖放手柄，与徽标同一套拖放机制（抓取偏移 + 一次拖动一条历史），赛事信息块挂在说明表下方随之移动；**定位口径单一来源**：MapSheet 导出 `layoutTitleAnchor/layoutDescOrigin/layoutDescBlockH/layoutInfoLines`，LayoutLayer（打印/预览/导出共用）与预览手柄共用同一几何，prove-phase-i 断言拖后坐标在渲染标记中生效（标题 text x=315/y=89.1、说明表首格 x=42、赛事信息随行）。**输入实时生成**：右栏全部输入经 apply 写文档状态、MapStatic 同源重渲，prove-phase-i 以「面板受控输入值 = 文档值 = 图上赛事信息渲染值」同源断言验证。**口径说明（如实）**：主办单位按已批准的图四构图位于底部 credits 行，未做成独立可拖块；可拖的标题块承载赛事名 + 标准行。若日后要主办单位单独任意粘贴，加一个 org_pos 即可，本期未做、不冒充 |
| ⑥ | 密度：右栏 228px 级、左栏 176–208px、说明表行高 19px、地图优先 | ✓（一处已改回） | Inspector 228px ✓、左栏 survey 208px / course 176px ✓、compact 说明表 19px ✓；**偏差修正：LayoutPanel 宽度 264px → 228px**（与规格及 Inspector 对齐，本期改回） |

- **四工位证明图**：`scripts/proof-station1..4.png`——由 prove-phase-j 生成四页 HTML（真实组件 SSR + 应用真实构建 CSS），经 WeasyPrint 渲染 + pdftoppm 出图（复现脚本 `scripts/prove-phase-j-shots.sh`）。示例数据 = UBC 校园赛那套（SAMPLE_MAP + 城市定向挑战赛版面）。逐图目检：工位 1 步进器当前态 + 底图配准/设置栏；工位 2 五组符号栏 + 地图 + 实勘总览计数（路径 3/人工物 3/水体 4/植被地貌 16/注记 2、地物 28）；工位 3 线路工具 + 19px 纯符号说明表；工位 4 成品预览（说明表/赛事信息/刷白角）+ 面板四节顺序。渲染器差异如实注记：本机 Chromium 受策略管控拒绝无头启动（未绕过），WeasyPrint 下 range 输入呈数字框、步进器脉冲呈实心点、SVG 文字白晕偏淡——均为取景工具差异，非应用缺陷；工位 2 因 WeasyPrint flex 缺陷（高左栏在场时丢弃后续兄弟节点）由两次真实渲染 PIL 拼合，像素全部来自真实组件。
- **全量复跑（总闸）**：`npm run build` 绿（tsc 零错误）；vitest 五个证明文件 **43/43**（prove-symbols 2、prove-desc-picker 14、prove-phase-h 10、prove-phase-i 10、prove-phase-j 7）；prove-desc-table ALL CHECKS PASSED；prove-phase-i-pixels 5/5；后端 py_compile + pydantic 直测（Phase I 6/6、LayoutPos 往返/默认另测通过）。
- **诚实边界**：① 全部交互（工位点击、刷子拖动、徽标/标题/说明表拖放）未在真浏览器实跑，同前几期口径（tsc + 真实组件 SSR 断言 + 同源几何/同渲染函数推定）；② 工位证明图为 WeasyPrint 渲染，与真实浏览器像素不完全一致（差异已注记），版式与状态以断言为准；③ 主办单位不可独立拖放（见 ⑤ 口径说明）。
- 改动文件：`frontend/src/components/editor/LayoutPanel.tsx`（宽度 264→228）、`frontend/src/components/MapSheet.tsx`（版面几何助手 + LayoutLayer 锚点化）、`frontend/src/components/editor/LayoutPreview.tsx`（标题/说明表拖放手柄）、`frontend/src/lib/types.ts` 与 `backend/models/maps.py`（LayoutPos/desc_pos/title_pos）、`frontend/scripts/prove-phase-h.test.tsx`（夹具补 whiteout_strokes/title_pos/desc_pos）；新增 `frontend/scripts/prove-phase-j.test.tsx`、`frontend/scripts/prove-phase-j-shots.sh`、`frontend/scripts/proof-station1..4.html/png`。未推送 GitHub。

### Phase J 补记（2026-11-10，主办单位独立可拖放 · org_pos，本地完成，未推送）

Phase J ⑤ 的口径说明留下的唯一缺口已补齐——Lijian 的原话是「徽标、赞助单位、主办单位等在图纸选定位置直接粘贴」，主办单位此前只躺在底部 credits 行，本项把它独立成块。至此版面要素（赛事名标题块/检查点说明表/主办单位/赞助徽标）全部可拖放，无剩余缺口。

- **模型**：`MapLayout` 加 `org_pos: Optional[LayoutPos] = None`（图纸分数，语义 = 主办块**中心锚点**，与 title_pos 同口径）；后端 `models/maps.py` + 前端 types.ts（MapLayout/DEFAULT_LAYOUT）镜像，兼容做法同 desc_pos/title_pos。pydantic 直测 9/9（默认 None、带值往返无损、旧文档缺字段回 None、MapCreate/MapUpdate/MapOut 三处默认、越界值被拒、显式 null 序列化为 null）+ py_compile 通过。
- **渲染（几何单一来源）**：MapSheet 新增 `layoutOrgAnchor(map)`（与 layoutTitleAnchor/layoutDescOrigin 并列，LayoutLayer 与预览手柄共用）。org_pos 为 **null 时行为与 Phase J 逐像素一致**：主办单位仍在底部 credits 行（`主办单位：…`，14px/600），锚点函数此时返回 credits 行文字的中心，供手柄贴合。org_pos 有值时：credits 行不再画主办单位（防重复），改在锚点处画独立文字块 `layout-org-block`——文案「主办：{organizer}」，字号/样式与标题块副行同级（13.5px、#444、白晕描边），textAnchor=middle。LayoutLayer 即打印/PDF/导出的唯一渲染路径，几何同源自动成立。
- **预览与面板**：LayoutPreview 新增 `layout-org-handle`（与标题块/说明表同一套手柄机制：抓取偏移、一次拖动一条历史、刷白模式下禁用）；org_pos 为 null 时手柄正贴 credits 行，第一次拖动即写入 org_pos 把主办块「撕」出底部行——与其余要素「拉过去粘贴」的模型一致。LayoutPanel ②节主办单位输入下加状态行 `layout-org-pos-status`（「主办单位位置：跟随底部 / 已定位（可拖动）」）+ 已定位时出现「恢复默认位置」按钮 `layout-org-pos-reset`（org_pos 置 null）。实现中修正一处真实版式问题：状态行与按钮横排会超出 228px 面板内容宽，改为状态行整行 + 按钮次行右对齐（证明图复核干净）。预览底部提示文案同步补「主办单位」。
- **证明**：prove-phase-j 新增 ⑦ 共 1 项（套件 7→8 项）：锚点数值断言（{0.16,0.86} → (168, 1277.1)；null → credits 中心 (110, 1464)）、已定位渲染断言（org-block 标记/x/y/文案齐备且全图无「主办单位：」重复）、手柄位置分数与锚点同源（left 16% / top 86%，容差比对）、面板两态断言（已定位+重置按钮 / 跟随底部且无按钮）；null 路径断言 credits 原样、无 org-block —— 即「与 Phase J 输出一致」。全量复跑：`npm run build` 绿（tsc 零错误）；vitest 五文件 **44/44**；prove-desc-table ALL CHECKS PASSED；prove-phase-i-pixels 5/5。`proof-station4.png` 已按 WeasyPrint 同法重出（station4 夹具带 org_pos {0.16,0.86}）：目检面板 ② 节状态行与重置按钮版式干净；图纸上主办块在 WeasyPrint/cairosvg 下被白晕描边洗淡（paint-order 不支持，已知证明工具局限，与既往各期标题/credits 文字同），另以去晕测试副本光栅核实——10 个字形（离线无中文字体呈豆腐块）精确落在锚点 (168, 1277.1) 处，位置与文案无误，真实浏览器渲染不受影响。
- **诚实边界**：主办块拖动交互未在真浏览器实跑（同前几期口径：tsc + 真实组件 SSR 断言 + 同源几何推定）；org_pos 锚点为块中心，文字宽度变化时块以中心为原点伸缩（与 title_pos 同语义）。
- 改动文件：`backend/models/maps.py`、`frontend/src/lib/types.ts`、`frontend/src/components/MapSheet.tsx`（layoutOrgAnchor + LayoutLayer 主办块/credits 条件）、`frontend/src/components/editor/LayoutPreview.tsx`（org 手柄）、`frontend/src/components/editor/LayoutPanel.tsx`（位置状态 + 恢复默认位置）、`frontend/scripts/prove-phase-h.test.tsx` / `prove-phase-i.test.tsx` / `prove-phase-j.test.tsx`（夹具补 org_pos；phase-j 新增 ⑦ 断言 + station4 夹具带 org_pos），`frontend/scripts/proof-station4.html/png` 已再生成。未推送 GitHub。
