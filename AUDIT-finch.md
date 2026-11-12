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

## 本地版 v1（2026-11-10，Windows 本地一键包 · 本地完成，未推送）

Lijian 决定不再依赖 Emergent 部署（额度制约），改走本地包：与生成器包同规矩（双击 bat → 起服务 → 浏览器开本地地址）。产物 `~/workspace/OrienteeringMap-Editor-Local-v1.zip`（约 366 KB，51 个文件，解压后约 1 MB），包内 README = 本仓库 `README-LOCAL.md`（含本地版章节与实测结果）。

- **数据层改造（操作面先行核查）**：全仓数据访问集中经 `lib/db.py` 的 `db` 对象，实际操作面仅 6 种、3 个集合——users（find_one/insert_one）、sessions（insert_one/find_one/delete_one）、maps（find_one/find+sort+to_list/insert_one/update_one($set)/delete_one/count_documents），全部平坦等值过滤 + 排除式投影。据此新增 `backend/lib/localdb.py`：Motor 接口兼容的 JSON 文件存储（每集合一个文件、内存驻留 + 每次写操作原子落盘、datetime 标签编解码保证会话过期比较语义与 Mongo 一致、insert_one 按 pymongo 口径给调用方 dict 回填 _id）。
- **开关**：`backend/lib/db.py` 重构为双分支——`ORIMAP_LOCAL=1` 走 LocalDB/LocalClient（ensure_indexes 空转、motor/pymongo 不再导入）；开关关闭时 Mongo 分支代码逐字保留、行为不变（已核对：无开关导入仍走 Mongo 分支）。数据目录：`ORIMAP_DATA_DIR` 环境变量，未设时默认 backend 同级 `data/`。备份口径 = 拷 data/ 目录。
- **单进程单端口**：`backend/server.py` 两处本地模式增补（均以 ORIMAP_LOCAL 为门）——lifespan 启动时跑一次 `seed.main()`（幂等：首启建演示账号 + 示例图，其后跳过）；API 路由之后注册 SPA 回退（真实文件直出、前端深链接回 index.html、/api 未命中仍 404、路径解析防穿越）。新增 `backend/run_local.py`：设 ORIMAP_LOCAL/ORIMAP_DATA_DIR/ORIMAP_FRONTEND_DIST 默认值、横幅打印「定向地图编辑器 · 本地版 v1 / http://localhost:25117 / 演示账号」、uvicorn 监听 127.0.0.1:**25117**。前端dist 定位有四级回退（env → 仓库 frontend/dist → 包内 frontend-dist 两处），仓库内直跑亦可。
- **演示账号**：沿用 seed.py 口径 demo@omap.cn / demo1234 + 示例图「示例 · 镜湖公园短距离」（28 地物 / 7 检查点）。
- **启动脚本与依赖**：根目录 `start_editor.bat`（与生成器 v6.17 的 bat 同构：查 import → 缺了 pip install → 跑入口 → pause）。依赖精简为 `backend/requirements-local.txt` 5 个包（fastapi/uvicorn/python-dotenv/pydantic/email-validator，与后端真实 import 集合核对一致——密码哈希走 hashlib、会话走 Cookie，均不依赖 requirements.txt 里的 passlib/pyjwt/motor 等）。
- **包构成**：start_editor.bat、README.md、backend/（server.py/seed.py/run_local.py/requirements-local.txt + lib/models/routers 源码，无 tests/pytest.ini/__pycache__）、frontend-dist/（npm run build 产物）、data/（仅说明 txt，首启自动生成三 json）。不含 node_modules。
- **实测（Linux 本机，专用 venv + 从组装好的包与最终 zip 各实跑一轮）**：localdb 单元自测（全操作 + datetime 往返 + 跨实例重读）全过；前端 `npm run build` 绿；HTTP 15 项全过——首页 200、/api/ 200、/login 深链回退 200、/api/nope 404、JS 产物 200、错密码 401、演示登录 200、/me 正确、示例图在列、建图 201 且 whiteout_strokes + layout 的 desc_pos/title_pos/org_pos 逐字往返、整图 PUT 后 desc_pos 移动/org_pos 置空/第二笔刷白往返一致；重启持久化——停服同目录重启后登录照旧、图数仍 2（种子未重复）、测试图 Phase I/J 字段全保留；最终 zip 解压到新目录冷启动再验一轮（首页 200、登录 200、示例图自动种子、data 三文件在包内生成）。
- **诚实边界**：Windows 真机双击 bat 未实跑（本机为 Linux；bat 与生成器包同写法，入口与服务本体已在 Linux 按同一路径实跑）；本地模式的指针交互未在真实浏览器逐项点测（与在线版共用同一前端构建产物，沿用 Phase I/J 组件级证明口径）；本地存储为整集合 JSON 写穿，底图 data URL 很大且图多时单次保存写盘量随 maps.json 体积增长——个人单机使用量下无感，未做分片优化。
- 改动文件：新增 `backend/lib/localdb.py`、`backend/run_local.py`、`backend/requirements-local.txt`、`start_editor.bat`、`README-LOCAL.md`；修改 `backend/lib/db.py`（双分支重构，Mongo 分支原样）、`backend/server.py`（本地模式种子 + 静态伺服）。未推送 GitHub。

---

# 版式调整（左下编辑栏）（2026-11-10，Finch，本地完成，未推送）

Lijian 实机跑起本地包 v1 后拍屏标注：线路设计工位里选中检查点时右侧是
检查点编辑栏、把说明表顶掉。原话：「把右侧的选择栏放在左下部分，红色箭头指
的位置。空出来的位置，随着输入自动产生检查点说明表。」

## 做法（Inspector 拆分，编辑体只写一份）

- `components/editor/Inspector.tsx`：地物/检查点两套编辑体抽成内部组件
  `SelectionEditor`（字段、Phase G 符号点选、删除按钮与原版逐项一致，只是换了
  容器）；新导出 `SelectionDock` 供左栏下段使用（testid `selection-dock`，
  未选中/选中已失效时只渲染一行提示 `selection-dock-hint`）。
- 右栏 Inspector 改为按工位路由：工位 1 不变（仍是唯一在右栏显示编辑体的工位）；
  工位 2 **恒定**实勘总览；工位 3 **恒定**紧凑说明表面板——选中检查点编辑时
  不再被顶掉。说明表本就是从 doc 状态派生渲染，编辑写入同一状态即实时同步
  （断言锁住，见证明 ③）。
- `pages/Editor.tsx`：工位 2/3 左栏改为纵向分段（上=符号库/工具栏，下=编辑坞），
  编辑坞 `max-h-[55%]`、内部独立滚动；未选中时只剩一行提示不占高。工具提示
  文案同步改为「在左下方编辑，右侧说明表随输入自动更新」。
- 左栏宽度：实勘 208→224、线路 176→224（统一 `w-56`，两个变体的
  SymbolPalette 与编辑坞同宽）；右栏维持 228 未动。地图让位原则不变。

## 证明（frontend/scripts/）

- 新增 `prove-layout-shift.test.tsx` 5 断言：①工位 3 选中检查点时编辑坞含
  完整编辑体（编号/C–H 符号点选/F 尺寸/删除）且位于左栏符号库之下、右栏
  Inspector 只剩说明表面板；②实时同步——示例图 33 号点 D 列由「巨石 2.4」
  改为「壕沟 2.10」后，说明表该行 D 格变 2.10 且不再有 2.4（按行断言，34 号
  点同为巨石故不能全表断言）；③工位 2 选中地物时右栏总览常驻、编辑体在坞内；
  ④未选中坞收起为一行提示；⑤工位 1 编辑体仍在右栏。
- `prove-phase-j.test.tsx` 更新：密度断言改左栏 224（右栏 228 不变）；四工位
  证明页按新结构合成（工位 2/3 左栏=符号库+编辑坞纵向列，工位 3 以选中首个
  检查点的状态出图）。`prove-phase-j-shots.sh` 工位 2 两段合成改整栏切除、
  栏宽 224。
- 目检 `proof-station3.png`：左上线路工具、左下「检查点 1」编辑体（编号 31、
  C–H 齐全）、右侧说明表常驻且第 1 行高亮——两边同屏，符合标注要求。
  已知渲染差异（WeasyPrint flex 近似，非浏览器实况）：工位 3 图中编辑坞字段
  间距被纵向拉伸；工位 2 图中左下提示文字与符号栏末行轻微重叠。真实浏览器
  里编辑坞贴栏底、间距为组件设定值。
- 全量：vitest 55/55（7 文件）、prove-desc-table 全过、Phase I 像素全过、
  `npm run build` 通过。

---

# 文件保存/打开（四工位常驻）（2026-11-10，Finch，本地完成，未推送）

Lijian 15:04 追加：「四个步骤每一步都可以保存文件，以备在此功能区再次打开
此文件进行修改读写。」

## 做法

- 顶栏在「打印出图」左侧新增「保存文件」「打开文件」两钮（四工位常驻，
  testid `save-file-button` / `open-file-button` / 隐藏的 `open-file-input`）。
- **保存**（`lib/fileIo.ts`）：整份文档序列化为 `{地图名}.orimap.json` 下载——
  地物/检查点（含 *_sym 符号编号）/刷白笔迹/版面布局（含 title/desc/org 三处
  拖放位置与赞助）/base_transform/底图本身全量字段，不含 owner/时间戳等
  服务端字段。文件名做非法字符清洗。
- **打开**：读文件 → 前端先行校验（`parseMapFile`：非 JSON、缺名称、缺
  features/controls、关键数值字段非数字 → 中文报错、零请求、不建图）→
  后端模型校验导入。注意 `MapCreate` 本就不收 features/controls/base_image，
  故导入走三段：POST /maps（名称/比例尺/纸面/等高距 + base_transform/layout/
  whiteout 一并）→ PUT /maps/{id}（地物/检查点等 MapUpdate 全集）→
  PUT base-image（文件带底图时）；任一段失败 DELETE 回滚半成品。后端 422 时
  优先展示其 detail 里的首条错误（如 loc+msg）拼成中文提示。
- **工位恢复**：当前工位持久化 sessionStorage（`lib/stationStore.ts`，
  key `orimap:station`，工位 state 以它初始化、切换即写回）；导入成功后
  navigate 到新图，Editor 重新挂载即落在同一工位继续编辑，读写照常走现有
  自动保存。重名不阻断（图库原行为）。
- 前端 `MapCreate` 类型补齐可选 base_transform/layout/whiteout_strokes
  （后端模型早已支持，前端类型缺失而已；lib/api.ts 未改）。

## 证明

- `prove-file-io.test.tsx` 6 断言：导出字段全集（14 个可编辑字段逐一在场、
  服务端字段不在场）；serialize→parse 往返无损（whiteout 两笔、layout 三个
  pos、base_transform、33 号点 d_sym=2.10 逐项深等）；带底图时 baseImage
  正确分流；文件名清洗；坏文件 7 种报错路径全中文；stationStore 存读往返
  与坏值回落工位 1。
- `prove-file-io.py`（本地后端 venv 实跑）：同一字段集喂真实 pydantic
  MapCreate/MapUpdate/BaseImageIn/MapOut 往返无损（点位元组/列表已归一比较；
  controls/features 为"文件已有字段不丢不改"，模型补默认值不算丢）；
  5 种坏内容（刷白半径 0、layout 坐标越界、伪造 kind、比例尺过小、空名）
  全部被模型拒绝。
- 冷启动包 HTTP 实测（见下节）：导入三段链全剧本 + 坏 PUT 422 + DELETE
  回滚，全部通过。

## 本地包 v1.1

- 沿 v1 组装：stage 目录 → `~/workspace/OrienteeringMap-Editor-Local-v1.1.zip`
  （345,334 字节；根文件夹 OrienteeringMap-Editor-Local-v1.1/；本次剔除了
  v1 误入包的 __pycache__）。`run_local.py` 版本横幅升「本地版 v1.1」；
  包内 README 新增 v1.1 版式说明与保存/打开用法、冒烟结果。
- 冷启动冒烟（解压新目录、本地 venv 起服务）：首页 200、演示登录 200、
  示例图在列（28 地物/7 检查点）；导入链 HTTP 实测：POST 建图 201 →
  PUT 200 → base-image 200 → GET 读回逐字段无损（layout org_pos、刷白半径
  55、base_transform、d_sym 2.10、底图 data URL）；坏 PUT 返回 422、
  DELETE 后 GET 404。
- **本轮未推 GitHub**（按任务口径；留待 Lijian 在真机验收版式与文件功能后
  再决定推送时机）。

## 边界与已知问题（本两轮）

- 未做真实浏览器点击实跑：工位恢复、文件下载/选择器、拖拽编辑的浏览器行为
  由静态证明 + HTTP 剧本 + 状态逻辑覆盖，未在真浏览器点验；Windows
  start_editor.bat 本轮同样未在真 Windows 验（v1.1 沿用 v1 同一份 bat，
  而 v1 已被 Lijian 真机双击跑起——15:03 拍屏即本地包运行画面）。
- 顺带发现（本轮未动，属既有行为）：`MapUpdate` 后端模型与 Editor 的
  `toUpdate` 都不含 width/height——图面设定里改纸面尺寸只存本地草稿，
  刷新后会回到建图时的值；如需修，属单独一项小改。
  **→ 已在 Phase K0 修复（见下节）。**

---

# Phase K：外部评审四条落地（2026-11-10，Finch，本地完成，未推送）

背景：Lijian 批准外部评审四条全部排期（强对象编辑 / 跨工位共享状态 +
核勘状态 / 磁偏角建模 / 打印预检），其中磁偏角按 Finch 推荐补进。
第 2 条的「四工位共享一份数据」现状本就成立（单一 MapDoc），本期补的是
核勘状态与版本历史两个真缺口。实现顺序 K0→K3，每期全量证明 + 构建过闸
后才进下一期。新增纯函数库 `frontend/src/lib/geometry.ts`（吸附、插点、
线手术、布尔）、`lib/versions.ts`（差异摘要）、`lib/preflight.ts`（预检）。

## K0 纸张宽高持久化

- 后端 `MapUpdate` 补 `width/height`（必填，gt=0/le=5000）；前端
  `MapUpdate` 类型、`Editor.toUpdate`、`fileIo.parseMapFile` 的 update 体
  同步补上。`prove-file-io.py` 新增 4b 回归：建图 A4 横向 → PUT 改纵向
  → MapOut 读回仍为纵向；`prove-file-io.test.tsx` 的无损断言同步纳入
  width/height。

## K1 编辑基础 + 核勘状态

- **节点编辑**（实勘工位左栏新工具，快捷键 N，testid tool-nodes）：
  点选线/面后，点边线在最近段投影处插入节点（`insertVertexAt`，面含
  闭合段）；点节点（按下未拖动 <3px 判定为点击）删除节点，守护线 ≥2、
  面 ≥3，触限 toast 提示；拖动节点即既有 vertex 拖动，纳入此模式
  （select 模式行为不变；为支持点击判定，vertex 拖动加了 3px 起拖阈值，
  微抖不再误改）。编辑坞仍在左下、按选中对象自动切换，无改动。
- **吸附**（`snapPoint`）：节点拖动与新画地物落点吸附到附近地物的
  节点/边线投影，阈值 8 屏幕 px（按当前缩放换算），左栏开关默认开
  （testid snap-toggle）；拖动命中时图上画橙色圈（testid snap-hint）。
  自由手绘的流式落点、整对象拖动、检查点落点不吸附（密度/语义不合）。
- **核勘状态**：`Feature.surveyed`（后端 bool 默认 False；前端可选字段，
  旧文档/旧文件无此键即未核勘）；编辑坞勾选「已核勘」；实勘总览新增
  「已核勘 n / 总数」行（testid survey-surveyed-count）与清单 ✓ 标记；
  文件格式原样透传（往返证明覆盖）。

## K2 线编辑 + 多选

- 线手术（`geometry.ts`，等高线等线类同用）：选中线后左下编辑区出
  「线编辑」块——按节点序号**拆分**（`splitLineAt`，两半共享连接点、
  端点序号被拒）；**一键平滑**（Chaikin：≤10 点 2 遍、更多 1 遍，
  节点数 n→≤4n，端点保持）。**连接**在批量面板：正好两条线时出现，
  `joinLines` 试四种端点配对（含反向），容差 30 单位，连接点只留一份，
  核勘取两者 AND。
- 多选（纯 UI 状态，永不入文档）：Shift+点选切换成员、Shift+拖动框选
  （包围盒相交判定），画布成员描边（testid multi-outline/box-select-rect）；
  左下编辑坞 ≥2 成员时切批量面板：批量换符号（**仅同类**，跳过数 toast
  明示）、批量设核勘、批量删除；Delete 键对多选整组生效（一次历史步）。
  切工位/切工具/撤销重做都会清选择集。

## K3 布尔 + 版本 + 预检 + 磁偏角

- **面布尔**（`booleanOp`，Greiner–Hormann）：正好选中两个面时批量面板
  出「合并 A∪B / 相减 A−B」（A = 最后点选的主体）。**库选型**：离线 yarn
  镜像无多边形裁剪库（polygon-clipping/martinez/clipper/jsts/turf 均无），
  按项目既有纪律（Phase C 手写 PDF 同理）自研并明示边界：仅简单多边形
  （无自交、无孔）；输入先校验——自交、相邻重合节点、零面积、**顶点落
  在对方边上/共用顶点/共线重叠边**一律拒绝并给中文原因；B 完全在 A 内
  的相减会成孔洞 → 拒绝并说明；结果逐环自交复检，退化即整体取消、
  绝不静默出错。证明用面积+顶点断言覆盖：重叠方形并/差、方向无关、
  不相交、包含、一刀两断（差集两环）、领结自交拒绝、顶点压边拒绝。
  结果面继承 A 的符号、置于 A 原绘图序位置，核勘取 AND。
- **版本快照**：文档加 `versions`（后端 `MapVersion/MapSnapshot` 模型，
  MapUpdate/MapOut 携带，MapCreate 不带、新图为空列表）；顶栏「版本」
  弹层：备注输入 + 存为版本（上限 10，FIFO）、每版显示与当前的差异
  摘要（`diffSummary`：地物/检查点增删改计数 + 改动对象名称（上限 8 条）
  + 设置变更项）；恢复任一版前自动把当前存为版本防丢。**差异只有计数
  与名称摘要，不做图形叠加对比**（如实口径）。版本不随 .orimap.json
  文件走（是图库内工作历史，不是地图内容）。
- **打印预检**（`preflight`）：顶栏打印按钮旁徽标三档（可正式出图/
  有待完善/草稿级），点开清单：比例尺/纸张、检查点代码（≥31、无重复，
  与线路工具同一口径）、每点 D 列特征、未核勘地物数、版面赛事名。
  **只提示、永不拦截**——打印按钮的 onClick 未动。生成器侧的线路审计
  未搬入（不重复造）。
- **磁偏角**：`declination`（后端 Create/Update/Out 均 Optional[float]
  -180..180；前端类型/文件格式第 15 字段同步）；图面设定加数字输入
  （清空即未填）；成品图标题副行在已填时注记「磁偏角 +15.0°」。
  **编辑器无地理参考，此字段纯元数据，不做任何几何旋转**（磁北建模在
  生成器侧）。评审第 3 条同时提的磁北线颜色/线宽/间距设置属生成器
  职责，编辑器无磁北线可设——此点如实记录，不在本期范围。

## 证明（全量，收尾复跑）

- vitest 全量 **86/86**（8 文件；含新增 prove-phase-k 31 项与两处旧断言
  口径更新：prove-phase-j 目录计数排除模式按钮 nodes、prove-file-io
  字段清单 14→15 并纳入 declination/纸张断言）。
- 后端 `prove-file-io.py`：往返无损 + K0 纸张回归 + K1 surveyed +
  K3 declination/versions 往返与旧文档兼容 + 8 种坏内容拒绝。
- `prove-desc-table.mts` ALL CHECKS PASSED；`prove-phase-i-pixels.py`
  ALL PIXEL CHECKS PASSED；`npm run build`（tsc -b && vite build）通过。
- 工位截图重出目检：proof-station2 左栏「节点编辑/对象吸附」在位、
  右栏「已核勘 0 / 28」行在位；proof-station3 无变化无回归。

## 本地包 v1.2

- stage 组装 → `~/workspace/OrienteeringMap-Editor-Local-v1.2.zip`
  （391,247 字节，51 文件；data 只含占位说明，首启自建演示数据）。
  `run_local.py` 横幅升「本地版 v1.2」，包内 README 新增 v1.2 更新节。
- 冷启动冒烟（stage 目录、本地 venv 实跑）：横幅 v1.2、首页 200、
  演示登录 200、示例图在列（28 地物/7 检查点）；新字段 API 往返：
  纸张 1050×1485→1485×1050 PUT 后读回不变、declination=15.0、
  首地物 surveyed=true、versions[1 条带完整快照] 全部逐字读回。
- **本轮未推 GitHub**（按任务口径）。

## 边界与已知问题（Phase K）

- **未做真实浏览器点击实跑**：节点点选/删除的指针分发、多选框选拖动、
  布尔/连接按钮、版本恢复、预检弹层均为组件 SSR 断言 + 纯函数证明 +
  API 往返覆盖，指针路径与既有已验证工具共用同一分发代码；本机无
  headless 浏览器，未逐项点测。Windows start_editor.bat 沿 v1.1 已在
  Lijian 真机验证过的同一路径，本轮未重复实跑。
- 布尔稳健性边界（已在代码与 UI 文案明示）：共线重叠边即使只部分
  重叠也整单拒绝（保守）；结果环保留原顶点，可能含共线冗余点，
  不影响渲染与后续编辑；超大环（数千节点）为 O(n²) 校验，未做性能
  优化（地图面地物节点量级下无感）。
- 版本差异摘要深度：按对象 id 比对增删改 + 设置项清单；不比较底图
  像素、不做几何形变高亮；恢复版本时底图图片本身不在快照内（底图
  不属于可编辑内容快照，恢复不换底图——如实口径）。
- 吸附提示圈只在节点拖动时出现；新画落点吸附无预览圈（落点即结果，
  可见）。框选为包围盒相交判定：长线斜穿框外但包围盒入框会被选入，
  属宽松口径（宁多选可 Shift 点掉），已在 AUDIT 明示。

## 本地版 v1.3 —— 打开就是四工位编辑界面（2026-11-10 晚）

需求（用户原话）：「我希望现在打开就是四步骤界面」——双击启动、浏览器打开后
直接落到四工位编辑界面，不要先过登录页和地图列表页。端口仍 25117。
打包 `~/workspace/OrienteeringMap-Editor-Local-v1.3.zip`（结构与 v1.2 同，
另剔除了 v1.2 误含的 `__pycache__` 编译缓存 14 项，运行时自动再生、无影响）；
**未推送 GitHub**。

### 实现

- **后端自动登录（仅本地模式）**：`routers/auth.py` 的 `GET /auth/me` 改为直接
  取 Request/Response：先走原 `get_current_user`；抛 401 时——非本地模式原样
  上抛（行为逐字不变）；本地模式（`lib.db.LOCAL_MODE`，即 `ORIMAP_LOCAL=1`）则
  查种子演示账号（`seed.DEMO_EMAIL`，常量单一来源、import 无环已实测），
  经原 `start_session` 签发 httpOnly 会话 cookie 后返回该用户。已有任何有效
  会话优先，不会被顶成演示账号；register/login/logout 三个端点未动。
  响应模型新增 `MeOut(UserPublic) + local_mode: bool = False`（`models/auth.py`）
  ——这是前端判断本地模式的**唯一信号**，不靠猜 URL。
- **前端直达**：`pages/Landing.tsx` 在 `me.local_mode` 为真时进入重定向分支：
  拉地图列表（query 仅本地模式 enabled）→ `<Navigate replace>` 到
  `lib/directTarget.ts` 的纯函数决策：localStorage 记录的上次图（`lib/lastMapStore.ts`，
  key `orimap:lastMap`；打开任一地图时由 Editor 加载副作用写入）还在 → 它；
  否则列表首位（GET /maps 按 updated_at 降序 = 最近编辑；首启即示例图）；
  列表为空 → 落 `/maps`。列表未到时是中性加载圈（testid local-direct-loading），
  列表请求出错时落 `/maps`。非本地时 Landing 渲染与旧版逐字一致（含 nav 分支）。
  落地工位 = stationStore 既有记录（Editor 初始 state 读 loadStation，未改其实现）。
- **回得去**：Editor 顶栏返回键由纯图标改为 `size="sm"` + 文字「**全部地图**」
  （aria-label 同步，testid editor-back-button 不变，goBack 行为不变：先按需
  保存再 navigate("/maps")，导入文件的「停留在当前工位打开」逻辑不受影响）。
  Dashboard 在本地模式隐藏「退出」按钮（退出后 /me 会立即自动登录弹回，留着
  只会误导）；在线模式照常显示。
- **版本与说明**：`run_local.py` VERSION → 「本地版 v1.3」，横幅加一行
  「打开即自动登录、直达上次编辑的地图（四工位界面），无需输账号」；
  README-LOCAL.md 升 v1.3（用法第 3/4 步改写、差异表、v1.3 更新与实测结果）。

### 在线/Mongo 模式零变化的论证

- 后端：自动登录分支被 `LOCAL_MODE`（环境变量派生、模块级常量）整体门控；
  非本地时 `except HTTPException` 的第一句就是原样 `raise`，register/login/
  logout 与 `get_current_user` 本体零改动；MeOut 只是给 /me 响应多带一个
  默认 False 的字段（在线恒 False），UserPublic 形状不变。
- 前端：重定向分支以 `me.data?.local_mode` 为唯一开关；该字段在线不存在/为假，
  分支不进入、maps 查询 enabled=false 不发请求，Landing/Dashboard/Editor 的
  在线渲染路径与旧版一致（Dashboard 退出按钮仅在 local_mode 为真时隐藏）。
- 实测对照：真 motor/pymongo 环境（临时 venv、dummy MONGO_URL、不设
  ORIMAP_LOCAL）起服：无 cookie 的 GET /api/auth/me 与 GET /api/maps 均 401，
  与改版前一致（401 在触碰数据库之前由会话校验抛出，故无需真 Mongo 即可证明门不变）。

### 验收实测

- vitest 全量 **98/98**（原 86 + 新 `scripts/prove-local-direct.test.tsx` 12 项：
  directTarget 全分支、lastMapStore 往返/空 id/抛错存储、Landing 本地重定向与
  加载门 SSR 断言、在线分支原样渲染断言）；`npm run build` 绿；
  prove-file-io.py、prove-desc-table.mts、prove-phase-i-pixels.py 复跑全过。
- 后端 HTTP 全剧本 `scripts/prove-local-direct.py` **24/24**：本地模式无 cookie
  /me → 200 + local_mode true + 演示账号 + Set-Cookie；示例图 28/7；地图
  POST 201 / GET / PUT 改名往返 / DELETE 200 / 再 GET 404；第二个无 cookie
  客户端再次自动登录且最近编辑图排首位；错密码 401、真实登录 200；退出后弹回；
  SPA 首页与 /maps/<id> 深链接 200。对照组在线模式 401×2 + 无 local_mode 授予。
- **最终 zip 冷启动冒烟**：解压到全新目录（data/ 仅占位 txt）→ 以包内
  `run_local.py` 起服（横幅 v1.3）→ 全新 cookie jar 序列 7/7：GET / 200 →
  /auth/me 200 自动登录 → 列表含示例图 → 直达目标图全文 200（28/7）→
  /maps/<id> 深链接 200；data/ 内 users/maps/sessions.json 已在包内生成。
- proof-station2 已重出目检：步进器、左栏节点编辑/对象吸附、右栏实勘总览
  （已核勘 0/28）构成无回归。

### 诚实边界

- **自动登录只适用于单机单用户**：能打开本机 25117 端口者即等同演示账号
  本人；服务只听 127.0.0.1。若用户日后在本地注册了第二个账号，其图不会成为
  自动登录的落点（自动登录恒为演示账号；已登录的第二账号会话优先、不受影响）。
- 工位恢复沿用 stationStore 既有设计：**sessionStorage（会话级）**——同一
  浏览器会话内回到上次工位；浏览器完全重启后工位回到第 1 工位（图仍直达
  上次那张，图 id 在 localStorage 里是持久的）。这是 stationStore 文件头
  明示的既有口径，本版未改动；若日后要跨重启也恢复工位，改一行存储介质即可。
- 本地模式「退出」语义即「立刻被自动登录弹回」，已实测并在 README 写明；
  故 Dashboard 隐藏该按钮、Landing 不再是本地入口。
- 浏览器端跳转本体（首页 → 编辑页 → 工位恢复）未在真实浏览器点击实测
  （本机无 headless 浏览器）：数据链逐段由 HTTP 实测 + SSR 断言 + 纯函数
  单测覆盖，跳转本体是 react-router 的声明式 `<Navigate>` 与既有
  loadStation 初始 state（v1.1 已实机验证过同一路径）。
- 换包口径（与前版相同）：新文件夹解压 → 把旧包 data/ 整个拷入 → 双击
  start_editor.bat；他的 20261113 若是最近编辑/上次打开的图，即为直达落点；
  浏览器与旧版同源（localhost:25117），同浏览器的会话与 lastMap 记录天然延续。

## 本地版 v1.4 —— 回程自动对齐（2026-11-10 晚，本地完成，未推送）

需求（用户已批准）：工作流「生成底图 → 编辑器实勘 → 导出 .omap → OOM 精修 →
OOM 导出图片回编辑器当底图 → 线路设计」中，回程图片此前要手拖配准；本版一键
自动对齐。打包 `~/workspace/OrienteeringMap-Editor-Local-v1.4.zip`（363,018 字节，
37 文件，结构同 v1.3、data 首启干净）；端口仍 25117；**未推送 GitHub**。

### 变换语义（先行摸清，Phase D 定版口径的复述与固化）

- 渲染本体（MapSheet.tsx）：底图 `<image>` 占满全纸面 + `preserveAspectRatio=
  "xMidYMid meet"`（即恒等变换下底图 = meet 拟合居中矩形，只由宽高比决定），
  外层 `<g>` 再施加 `baseImageTransform` = T(dx, dy) ∘ S(scale 绕图纸中心)，
  序列化为 `translate(cx+dx cy+dy) scale(s) translate(-cx -cy)`。
- 落位矩形（图纸坐标，应用内部单位，U_PER_MM = 5 单位/mm）：meet 拟合
  fit = min(W/nw, H/nh)、w0/h0/x0/y0 居中，再 x = cx + (x0−cx)·s + dx、
  y 同理、w = w0·s、h = h0·s——与 Editor 原 baseFrame 内联公式逐项一致。

### 实现（纯前端文档逻辑，后端零改动、零新字段）

- **新增纯函数库 `frontend/src/lib/basePlacement.ts`**：`meetFitRect`（恒等落位）、
  `basePlacementRect`（现底图落位 = meet + 变换）、`transformForPlacement`
  （逆运算：给定目标左上角 + 宽度解出 {dx, dy, scale}，等比缩放构造上保证
  高度恒随图片宽高比、**不存在非等比拉伸的代码路径**）、`planBaseReturn`
  （三分支计划，见下）。Editor 的 baseFrame 已改为调用 `basePlacementRect`，
  校准框与规划器共用同一公式、永不漂移。
- **入口**：Inspector 工位 1 底图面板新增「回程对齐：导入 OOM 精修图」
  （testid base-return-align-button / base-return-file-input；有底图时在
  「更换/移除」下方并附说明，无底图时在上传区下方并注明回落口径），新 prop
  `onReturnAlignBase`（Editor 传入，既有证明的 Inspector 调用点已同步补桩）。
- **流程**（Editor `returnAlignBase` mutation）：先本地算计划再上传——
  fileToDataUrl 压缩 → 载入新图取其（存储态）自然尺寸 → 文档有旧底图时载入
  旧图自然尺寸并以现行 base_transform 算旧落位矩形 → planBaseReturn 出计划；
  计划 scale 越界（后端上限 20）或图片载入失败则在上传前中止、旧图不动。
  上传走既有 `PUT /maps/{id}/base-image` 端点；成功后一次 replaceDoc 同时写入
  新底图与计划变换，变换经既有 1.2 秒防抖自动保存（toUpdate 携带 base_transform）
  持久化——与任务口径「走现有自动保存通道」一致。文件保存/打开（.orimap.json）
  字段集本就含 base_image/base_transform，往返不回归（prove-file-io 复跑覆盖）。
- **三分支口径**（planBaseReturn）：① inherit——新图宽高比与旧落位矩形相差
  ≤1%：新图精确继承旧矩形（左上 + 宽高全等，逆运算往返断言锁定）；② width-anchor
  ——相差 >1%：按旧矩形**宽度对齐、左上角锚定**，高度随新图宽高比（绝不拉伸），
  toast 警告「新图宽高比与原底图不同（可能在 OOM 里被裁过）：已按宽度对齐、
  左上角锚定，请检查边缘是否对齐」；③ fallback——文档无旧底图：新图按**纸面
  宽度**放入、垂直居中（高图会上下溢出纸面而非缩进，口径明确），toast 注明。
  inherit/fallback 为 success toast。导入后拖动/缩放微调、透明度等走原有路径。

### 验收实测

- vitest 全量 **117/117**（原 98 + 新 `scripts/prove-return-align.test.tsx` 19 项：
  meet 三态 + 仅宽高比相关性 + 退化尺寸拒绝；落位变换数值断言 + 与渲染器
  transform 字符串口径对照；逆变换四组往返；inherit 精确继承（同宽高比异像素）、
  0.5% 判一致、2%/33% 走 width-anchor（x/y/w 等于旧矩形、h 随新宽高比且渲染
  宽高比恒等于图片宽高比）；fallback 全宽居中 + 高图对称溢出；Inspector 两态
  SSR 入口与文案断言）。`npm run build` 绿（tsc 零错误；chunk 警告为既有状态）。
- 既有证明复跑全过：prove-desc-table ALL CHECKS PASSED、prove-phase-i-pixels
  ALL PIXEL CHECKS PASSED、prove-file-io.py 后端模型往返 OK。
- **冷启动冒烟 10/10**（脚本对最终 zip 解压副本实跑；先在 stage 副本跑通、
  修正一处断言针脚自身的空格 bug 后对最终 zip 复跑全过）：横幅 v1.4、首页 200、
  自动登录 + 示例图 28/7、建图 201 → PUT 旧底图 → 整图 PUT 带 base_transform
  {20, 10, 1.2} → PUT 换新图 → GET 读回新图在位且变换逐字不变 → 磁盘
  maps.json 同步一致。即回程导入赖以持久化的「base-image 端点 + 自动保存变换」
  组合链实证无损。
- proof-station1 已重出目检：底图面板底部「回程对齐：导入 OOM 精修图」按钮
  （十字准星图标）+ 说明文字在位，与透明度/位置与大小/缩放/重置/更换/移除
  版式整齐无错位（WeasyPrint 取景差异同前：range 呈数字框等）。

### 诚实边界

- **对齐成立的前提**：回程图为 OOM 导出的整张图、未裁剪——落位继承是纯图纸
  几何（新图占据旧图在纸上的矩形），不做任何地理配准耦合（按任务口径）；
  裁过的图触发 >1% 宽高比提醒并按宽锚定，边缘靠手拖兜底。
- 旧图自然尺寸在导入时按需从其 data URL 现载（不依赖 Editor 的 baseNatural
  状态时序）；新图自然尺寸取压缩存储后的实际像素（fileToDataUrl 等比压缩，
  宽高比不变，落位只依赖宽高比）。
- 文件选择/图片载入的浏览器端交互未在真浏览器点击实跑（本机无 headless
  浏览器）：数学由纯函数证明全覆盖、入口由 SSR 断言锁定、持久化由 HTTP
  冒烟实证。Windows start_editor.bat 沿 v1.1 已在 Lijian 真机验证过的同一
  路径，本轮未重复实跑。在线/Mongo 模式零变化：本版无后端改动、无新字段，
  前端改动均为既有文档字段的读写路径（base_image / base_transform）。
- 换包口径（与前版相同）：新文件夹解压 → 把旧包 data/ 整个拷入 → 双击
  start_editor.bat → 打开 http://localhost:25117 直达上次的图；回程对齐在
  工位 1 底图面板。

## 本地版 v1.5 —— 网站首页加回本地包（2026-11-10 晚，本地完成，未推送）

需求（用户原话）：「那就把这页加上。我能看到总效果。」——本地包里要能打开
Emergent 做的网站首页（Landing），看到产品上线后的完整门面与全流程。
打包 `~/workspace/OrienteeringMap-Editor-Local-v1.5.zip`（363,661 字节级，
37 项、结构同 v1.4、data 首启干净）；端口仍 25117；**未推送 GitHub**。

### 实现

- **预览路由 `/welcome`**（App.tsx 新增一行）：渲染 `<Landing preview />`。
  Landing 新增可选 prop `preview`（默认 false）：为真时跳过 v1.3 的本地
  直达分支（重定向条件 `local && !preview`；maps 查询 enabled 同步加
  `&& !preview`），整页原样渲染。`/` 的行为逐字未动——非 preview 时
  Landing 与 v1.3 完全一致（既有 prove-local-direct 12 项断言原样复跑通过）。
- **本地全流程点通**（同一份渲染、去向按模式分流）：本地预览时账号已自动
  登录（authed 恒真），故顶栏呈「我的地图」→ /maps；主 CTA「开始制图」
  authed 分支 → /maps；「用演示账号体验」由写死 /login 改为
  `local ? "/" : "/login"`——本地点它即走 v1.3 直达（自动登录 → 上次图编辑器），
  不落登录表单；在线时仍是 /login，逐字旧行为。由此本地可点通
  首页 → 图库 → 编辑器（或经演示按钮直达编辑器）整条链。**与访客原样的
  差别仅此一处且是刻意的**：本地顶栏是已登录态而非「登录/免费注册」——
  因为本地用户确实已登录，硬装未登录态会把按钮指向登录表单、断了
  「经自动登录顺流进入应用」的口径。页面版式、文案、示例图与在线版一致。
- **入口（仅本地模式，`me.data?.local_mode` 门控，与 v1.3 的 Dashboard
  隐藏退出按钮同法）**：Dashboard 页眉在用户名左侧加「网站首页」
  （testid dashboard-welcome-link，Home 图标 + 文字链到 /welcome）；
  Editor 顶栏在「全部地图」后加同名入口（testid editor-welcome-link；
  Editor 为此新增 useMe 读取——即应用级缓存的 ["me"] 查询，与鉴权门共用、
  无额外请求）。在线模式两处均不渲染，界面零变化。
- **后端零逻辑改动**：仅 run_local.py 的 VERSION →「本地版 v1.5」与横幅
  新增行（一行 v1.5 说明替换 v1.4 说明行）；README-LOCAL.md 升 v1.5
  （用法第 5 步、差异表、v1.5 更新与实测章节）。

### 文案核对（逐句比对 Landing 与现行功能，只改文案、未动功能）

1. **主视觉副文案**：旧「从空白画布或底图描绘开始……导出即可打印上赛场」
   未提产品主线 → 改为「跟着「制作地图 → 实勘修图 → 线路设计 → 版面设计」
   四步流程走完一张图：……最后拼出能打印上赛场的成品图」。
2. **统计行**：「31 / ISOM 符号」→「31 / ISOM 地图符号」；
   「1:4000+ / 多种比例尺」→「5 / 档比例尺 · 1:4000 起」——旧写法方向
   含混：SCALES 实为 [4000, 5000, 7500, 10000, 15000] 五档；
   「A4/A3 / 打印版面」→「A4/A3 / 横竖打印版面」（PAPERS 实为 A4/A3 × 竖/横）。
3. **功能卡 1（ISOM 符号绘制）**：「31 个 ISOM 常用符号」→「31 个 ISOM
   地图符号加文字注记」——与符号库实数对齐（SYMBOLS 32 条 = line 12 +
   area 10 + point 9 = 31 个地图符号 + text 1 个注记，本轮程序化复核）。
4. **功能卡 2（底图描绘）**：旧文案只有透明度且「在上面一层一层描出新地图」
   暗示并不存在的图层功能 → 改为「可拖动对齐、缩放配准、调透明度，在上面
   描出新图；OOM 精修过的图还能一键回程对齐导入」（Phase D 配准 + v1.4 回程
   对齐均为现行功能，旧文案漏写）。
5. **功能卡 4（说明表与导出）**：旧「按 IOF 规范自动生成检查点说明表，
   一键导出 PNG / SVG 或直接打印」→「检查点说明表按 IOF 图形符号自动生成，
   C–H 各列可点格选符号；一键导出 PNG / SVG / PDF 或直接打印」——补
   Phase E/G（图形符号 + 点格点选）与 Phase C 的 PDF 导出（旧文案漏写 PDF）。
   核对后未改：路线设计卡（原文与现行一致）、眉题「ISOM 2017-2 · IOF
   检查点说明」、页脚。

### 验收实测

- vitest 全量 **127/127**（原 117 + 新 `scripts/prove-welcome.test.tsx` 10 项：
  本地 preview 整页渲染且无重定向/加载门；本地三入口的 href 逐字断言
  （我的地图 /maps、开始制图 /maps、演示按钮 /）；文案在位断言（四工位、
  PDF、点格选符号、回程对齐、31 符号新口径、旧误导文案不在场）；在线已登录
  与访客 preview 的去向与旧版逐字一致（/maps、/login、/register）；App 路由级
  /welcome 挂载断言；Dashboard/Editor 入口仅本地出现（href=/welcome）、
  在线不渲染；proof-landing.html 生成）。`npm run build` 绿（tsc 零错误；
  chunk 警告为既有状态）。断言针脚修过两轮（href 在 SSR 标记中位于
  data-testid 之后、按钮 class 串长逾千字符——最终按 testid 后 80 字符内
  正则取 href，六个失败均为针脚问题、实现未动）。
- 既有证明复跑全过：prove-desc-table ALL CHECKS PASSED、prove-phase-i-pixels
  ALL PIXEL CHECKS PASSED、prove-file-io.py 模型往返 OK；后端全剧本
  prove-local-direct.py 复跑 **ALL PASS**（24 项：本地自动登录/CRUD +
  在线对照 401×2 + 无 local_mode 授予；在线 venv 为本轮临时重建）。
- **最终 zip 冷启动冒烟 11/11**（全新目录解压 → 包内 run_local.py 起服）：
  横幅 v1.5 且含「网站首页」说明行；GET / 200；**GET /welcome 200**
  （新路由深链接经 SPA 回退）；无 cookie /api/auth/me 200 自动登录
  （local_mode true + 演示账号 + om_session cookie）；示例图在列且
  28 地物 / 7 检查点；GET /maps/<id> 200（直达目标不回归）；GET /login 200；
  data 三 json 在包内首启生成。（README 章节系打包后补写，已刷新包内
  README 并重新打包、冒烟对最终 zip 复跑仍全过。）
- **proof-landing.png 已出并目检**（`scripts/prove-landing-shots.sh`：
  prove-welcome 生成 proof-landing.html（访客视角真实 Landing + dist 真实
  CSS）→ WeasyPrint 单页 1560 宽渲染 → 按页底色裁掉 min-h-svh 撑出的空白尾）：
  页眉（登录/免费注册）、主视觉（四工位新文案）、统计行（31 / 5 档比例尺 ·
  1:4000 起 / A4/A3 横竖）、示例图、四张功能卡（新文案逐字在位）、页脚，
  一页完整。

### 诚实边界

- **渲染器差异（效果图）**：WeasyPrint 对 grid 支持有限——主视觉左右双栏与
  功能卡四列在效果图里纵向堆叠（真实浏览器为横排）、英雄图上的浮动小卡
  （Control 提示与缩略说明表）位置/呈现有别、背景等高线描画动画为静态帧；
  内容、文案、去向以 SSR 断言为准，与既往各期证明图同一口径。
- 本地预览的浏览器端点击跳转本体未在真浏览器实跑（本机无 headless
  浏览器）：去向由 SSR href 逐字断言锁定，导航机制与 v1.3 直达同源
  （react-router 声明式 Link/Navigate，v1.3 已在 Lijian 真机验证过同一路径）。
- Editor 新增 useMe 后，在线模式编辑器会多一次 ["me"] 缓存查询的读取
  （与 RequireAuth 同 key、react-query 共享缓存，实际不发新请求）；
  入口仅 local_mode 时渲染，在线界面与行为零变化（SSR 断言锁定）。
- Windows 真机双击 start_editor.bat 沿 v1.1 已验证的同一路径，未重复实跑。
- 换包口径（与前版相同）：新文件夹解压 → 把旧包 data/ 整个拷入 → 双击
  start_editor.bat → 打开 http://localhost:25117 直达上次的图；网站首页从
  图库页右上角或编辑页顶栏的「网站首页」进入。

## 本地版 v1.6 —— 生成底图搬进第一站 + 回程对齐按钮修复（2026-11-11，本地完成，未推送）

需求（用户 2026-11-11 09:10 选定 A 路线，原话）：「A：把生成搬进编辑器第一站，
左边选范围直接生成底图」——起因是他真机使用 v1.5 的照片反馈：站 1 画布空白
（底图要在独立生成器里先生成、再导入编辑器、地图设置还要手抄），且右侧
「回程对齐：导入 OOM 精修图」按钮在 228px 面板里最后一个字被裁。
打包 `~/workspace/OrienteeringMap-Editor-Local-v1.6.zip`（739,619 字节，
58 项 = v1.5 结构 + generator/ 引擎夹 + 后端 2 新文件；data 首启干净）；
端口仍 25117；**未推送 GitHub**。

### 实现

- **引擎进包**：生成器引擎（orienteering_map.py 及其 8 个模块 + symbols.json
  + omap_data/ 官方符号集 + requirements）整夹放包内 `generator/`，以后升级
  整夹替换。取材口径：打包时 `OrienteeringMap-v6.22/` 文件夹尚不存在
  （主线 v6.22 植被分级开发中），用的是 `~/workspace/orienteering-map/` 根目录
  工作副本——与已交付的 v6.21 文件夹逐字节一致（打包前 diff 核对）。
- **后端异步生成任务**（新 `backend/lib/genjobs.py` + `backend/routers/generate.py`，
  仅本地模式有意义）：`GET /api/generate/available`（引擎文件 + generator-venv
  就绪标记齐全才报可用，理由中文）；`POST /api/maps/{id}/generate-base`
  （参数 pydantic 校验：经纬度/比例尺/等高距/图式/范围宽高与引擎 CLI 同界）
  → 202 + job_id，后台线程跑引擎子进程（参数与独立生成器 Web UI 等价：
  --lat/--lon 取范围框中心、--scale、--interval、--style、--extent-w/-h、
  --no-course、--out 到 data/gen-jobs/<job_id>，留最近 5 个）；同一时刻只许
  一个任务（重复提交 409 中文）；`GET /api/generate-jobs/{id}` 回状态、
  日志尾（引擎 stdout 逐行进日志、前端显示最后一行当进度句）、耗时。
- **登记与同步**：成功后产出 PNG 按**上传底图的同一存储口径**转换登记
  （Pillow 缩到长边 ≤2400、JPEG q85、白底——与前端 fileToDataUrl 同规），
  由 server lifespan 里的监视协程（仅本地模式）把结果写回地图文档
  （base_image + has_base_image + scale + contour_interval + declination，
  与 PUT base-image 端点同一条 $set 路径）——**关掉浏览器页签也不会丢**；
  前端在开着时经 replaceDoc 合并同一结果、自动切回上传模式看底图落图纸。
  **磁偏角数据源**：产物同名 .omap 文件根属性 `declination="…"`（全精度，
  首选），缺失时回退解析引擎 stdout 的磁偏角行；比例尺/等高距取产物
  -mapqc.json 的 map 节。不解析图片像素。
- **前端站 1 生成模式**（Editor + Inspector + 3 新文件）：Inspector 新增
  可选 props（baseMode/onBaseModeChange/genAvailable/genPanel，缺省 =
  v1.5 行为，既有证明零改动通过）；仅当后端报引擎可用时出现模式切换
  **[生成底图 | 上传底图]**（testid base-mode-switch），无底图的图默认
  生成模式、有底图默认上传模式（每张图只定一次，之后听用户的）。
  左侧主区域换成 `BaseGenMap`：MapLibre 经 CDN 引入（离线 yarn 镜像里
  没有 maplibre-gl 包；与生成器 Web UI 同法、同版本 4.7.1、同 OSM 瓦片源）；
  紫色范围框（#b400b4，与生成器同色）= 中心圆点拖动移动 + 四角方块拖动
  独立改宽/高（钳制 150~30000 × 100~26000 米，与引擎校验同界）；CDN 加载
  失败有中文回退面板（右侧填经纬度照样能生成）。`GeneratePanel` 放右侧：
  Nominatim 地点搜索、经纬度与范围宽高数字框（地图挂了也能改）、范围与
  图面尺寸读数、图式选择（自动/林地/短距离）、比例尺与等高距**与地图设置
  共用同一份值**（面板改 = 设置改，反之亦然）、生成按钮 + 任务状态块
  （进度句、已用秒数、日志尾、失败中文原因）；1.5 秒轮询，切工位不中断。
  纯逻辑在 `lib/baseGen.ts`（范围几何/钳制/格式化/请求参数构造），
  `lib/maplibreLoader.ts` 负责 CDN 注入与失败重试。
- **回程对齐按钮修复**：Inspector 两处（有底图/无底图分支）同 id 按钮改
  两行式——Button 改 `h-auto whitespace-normal py-1.5`，内排准星图标 +
  两行文字（主行「回程对齐」+ 小字 slate「导入 OOM 精修图」）；旧的单行
  全串断言在 prove-return-align 中按新口径改写（断言两行都在场、单行串
  不在场），19 项全过；高图裁切放大目检两行完整不裁（见验收）。
- **版本标记**：v1.5 在页面上本无版本字样（只有横幅与 README）——v1.6 在
  Editor 顶栏比例尺徽标旁加绿色小徽标「本地版 v1.6」（testid
  editor-version-badge，仅 local_mode 渲染，在线界面零变化）。
- **首启装引擎**：start_editor.bat 在后端依赖之后新增一段：无就绪标记时
  建 generator-venv 并 pip 装引擎 requirements + requirements-extra.txt
  （rasterio——HRDEM 与树冠植被分级所需；引擎本身对它做惰性导入，
  缺了自动退 SRTM/OSM 口径）；装失败只中文提醒、不挡编辑器启动，
  下次双击重试；成功写 `.orimap-gen-ok` 标记，后端可用性检查认这个标记
  （半截安装不会假报可用）。run_local.py VERSION →「本地版 v1.6」+ 横幅
  说明行换为第一站生成；README-LOCAL.md 升 v1.6。

### 验收实测

- vitest 全量 **149/149**（v1.5 的 127 + 新 `scripts/prove-base-gen.test.tsx`
  22 项：范围框几何——角点对称/跨度米数、闭合环序、拖角长/缩、中心十字
  钳制、极限钳制 {30000, 26000}、尺寸格式化、图面毫米换算；请求参数
  构造 1 正 5 拒（中文理由）；Inspector 模式切换 SSR（不可用时不出现、
  生成模式换面板且地图设置仍在、上传模式底图面板原样、两行按钮 +
  whitespace-normal）；GeneratePanel SSR（控件 testid 全在场、范围读数
  「600 m × 600 m / 1:10,000 / 60 × 60 mm」、运行中状态块含进度句与
  已用秒数、失败原因、完成文案）；BaseGenMap 壳；两张证明页生成）。
  `npm run build` 绿。既有证明复跑全过：prove-desc-table ALL CHECKS
  PASSED、prove-phase-i-pixels ALL PIXEL CHECKS PASSED、prove-file-io.py
  模型往返 OK、prove-local-direct.py **ALL PASS**（本地 + 在线 401 对照
  不变；在线 venv 本轮临时重建）。
- **真实端到端**（`scripts/prove-generate.py`，对组装好的 stage 包实跑，
  非仓库树）：包内 run_local.py 起服 → 无 cookie 自动登录 → 引擎可用 →
  建图 → POST generate-base（伊丽莎白女王公园 49.2418,-123.1126，
  600×600 米、1:10000、5 米、林地）→ 运行中重复提交得 **409** → 轮询至
  done（首跑 79 秒、复跑 **152 秒**；差值来自 Overpass/HRDEM 抓取的
  网络快慢）→ 结果 base_image 为 JPEG data URL
  （>100 KB）、磁偏角落在温哥华应有区间（14.5~16.5）内、比例尺/等高距
  与请求一致 → GET 地图文档：监视协程已把底图登记进文档、列表视图
  has_base_image 为真、**文档磁偏角与产物返回值逐字相等**、比例尺/等高距
  已同步 → 同图上经典上传/清除底图端点回归 200 → 删图。断言口径：
  首轮 24 项 23 过 1 败（败项是证明脚本误读：has_base_image 只在列表
  视图 MapSummary 上、不在 MapOut 上，改从列表断言后实现未动），
  复跑 **25/25 全过**。
- **最终 zip 冷启动冒烟 9/9**（全新目录解压最终 zip → 按 bat 口径建
  generator-venv 并装依赖写标记 → 起服）：横幅 v1.6 且含第一站生成说明行；
  / 与 /welcome 与编辑深链接 200；自动登录；示例图 28 地物 / 7 检查点；
  /generate/available 在冷包上为真。
- **效果图 3 张并目检**（`scripts/prove-base-gen-shots.sh`，真实组件 +
  dist CSS，WeasyPrint 渲染、生成页按 Phase J 先例用 PIL 按精确几何
  合成）：proof-station1-gen.png（顶栏含 v1.6 徽标、地图加载态、生成
  面板全控件、运行中状态块含进度句与日志尾、地图设置在下）、
  proof-station1-upload.png（上传模式 + 图纸）、
  proof-station1-upload-inspector.png（228px 高图：底图描绘面板全貌，
  「更换」与两行式回程对齐按钮——图标 + 主行「回程对齐」+ 小字
  「导入 OOM 精修图」逐字完整、无裁切，裁切放大复检一致）。

### 诚实边界

- **浏览器本体未实跑**（本机无 headless 浏览器，与各期同一边界）：
  MapLibre 的拖框/拖角交互本身未做真浏览器点击验证——其几何逻辑由
  baseGen 纯函数测试锁定、瓦片源/框样式/标记做法与已在用户真机跑通的
  生成器 Web UI 同源；UI 点击最终调用的后端端点已由 prove-generate.py
  按同一顺序实跑通过。生成结果在前端的合并/切模式由 Editor 完成
  effect 的代码路径 + SSR 断言覆盖，底图「落在图纸上」的最终视觉需
  用户真机首开确认（登记口径与上传底图完全一致，该路径 v1 起已真机
  验证）。
- **效果图渲染器伪差**（与 Phase J 同一口径）：WeasyPrint 的字距/盒模型
  与真实浏览器有别——证明图里右侧面板个别长行在右缘有半字裁切、
  模式切换的 grid 标签显得偏宽；这在 v1.5 未改动的面板内容上同样出现，
  是渲染器差异而非应用溢出（应用在真实浏览器 228px 面板自 v1.1 起
  正常运行，用户报告过的唯一溢出就是本次修掉的单行按钮）。
- Windows 真机双击 start_editor.bat 的**引擎首装段未实跑**（本机为
  Linux）：装包命令与标记逻辑在 stage/冷包上以 Linux venv 等价复跑
  通过（pip 装 matplotlib/shapely/pyproj/rasterio 等约 20~30 秒，
  Windows 上同为官方 wheel 路线、生成器包已验证）；bat 本体沿 v1.1
  已验证的写法增补，失败分支只提醒不拦截。用户首启若引擎装不上，
  编辑器照常打开、生成模式不出现，重新双击即可再装。
- HRDEM 在引擎侧仍是惰性能力：generator-venv 装齐 rasterio 时全功能
  （本次端到端即此口径），装失败则引擎自动退 SRTM 高程 + OSM 植被，
  生成仍可完成、精度下降——与独立生成器的既有口径一致。
- 换包口径（与前版相同）：新文件夹解压 → 把旧包 data/ 整个拷入 →
  双击 start_editor.bat（首启会多装一次生成引擎，约几分钟）→ 打开
  http://localhost:25117 直达上次的图；第一站对无底图的图默认停在
  「生成底图」，左侧拖紫框选范围、右侧点「生成底图」即可。

## 本地版 v1.7 —— 现场照片修图（2026-11-11，本地完成，未推送）

需求（用户 2026-11-11）：「能不能通过我在现场拍的照片来修改地图，比如区别
植物的高低疏密，增加石头或者其他人工建筑，选择道路宽度」+「拍摄照片有
坐标数据，可以利用」批准开发；开发中追加：实勘还会现场定起点/终点/检查点，
判读由三选一扩为四选一（新增「设点」）。打包
`~/workspace/OrienteeringMap-Editor-Local-v1.7.zip`（753,080 字节，59 条目
= v1.6 结构 + 后端 2 新文件；data 首启干净）；端口仍 25117；**未推送 GitHub**。

### 锚点调查结论（决定设计的一步）

- v1.6 前地图记录**没有**地理锚点：生成任务的参数里 lat/lon/extent/scale
  齐全，但登记监视协程只把 base_image + scale + contour_interval +
  declination 写回文档。本版在 genjobs 结果与登记 $set 里补 `geo_anchor`
  {lat, lon, extent_w, extent_h, scale, declination}（declination 取引擎
  实际使用的值——图面是按它旋转的，投影必须同角旋转）；前端完成合并
  同步一份。上传底图的图无锚点属正常，照片走拖拽落位（面板有明示）。
- 投影链全部复用既有事实源：引擎 Projector（kx=111320·cosφ、
  ky=110574、绕图心 +δ 旋转）→ 引擎 draw_map 版式（图框在整图
  8mm/底 12mm、整图 = 图面 +89×+30mm）→ lib/basePlacement 的 meet-fit
  放置矩形（底图被校准拖动时标记跟着走）。符号与地物/controls 模型
  零新造：植被面/点地物/道路线都写现有 Feature，设点写现有 Control
  （与第三站同一套数据）；Feature 与 Control 各加一个默认 None 的
  `photo_id` 溯源字段（与 surveyed 同款默认字段模式）。

### 实现

- **EXIF 解析**（新 `frontend/src/lib/exif.ts`，零依赖手写）：JPEG APP1 →
  TIFF IFD 链（大小端通吃）→ GPS IFD（经纬度 DMS 有理数、方向角 17 号
  标签）+ DateTimeOriginal（IFD0 DateTime 兜底）；(0,0) 视为无定位；
  任何结构异常返回空不抛错。HEIC 只识别 ftyp 品牌并明确报「读不出」
  （见诚实边界）。服务器不做第二套解析：客户端解析后随上传提交字段，
  后端只存。
- **后端**：新 `lib/photostore.py`（照片原图存 data/photos/<地图id>/
  <照片id>.<ext>，20MB 上限、data URL 解码校验、路径消毒）+ 新
  `routers/photos.py`（POST 上传 201 / GET 原图字节 / DELETE 文件+元
  数据），**仅 ORIMAP_LOCAL=1 时在 server.py 注册**，在线模式路由不
  存在（实测 404、鉴权门 401 不变）。MapPhoto/PhotoVerdict/GeoAnchor
  模型进 MapUpdate/MapOut（默认空，旧文档旧客户端无感）；删图连照片
  目录删、复制图连照片文件复制（文件不在则副本不带照片元数据）；
  版本快照不含照片（照片独立于文档内容存在，恢复版本不碰照片）。
- **前端**：新 `lib/geo.ts`（投影/逆投影、图框分数、圆/方形草稿、
  最近道路线、六档等级与三档道路/设点词汇、判读 JSON 解析与按文件名
  匹配合并——全部纯函数）；新 `lib/photos.ts`（上传走原图字节 data
  URL，不经 canvas 缩图，存档保留原 EXIF）；新
  `components/editor/PhotoPanel.tsx`（列表缩略图+状态、详情大图与点开
  放大、坐标/时间/朝向/落位来源、四选一判读表单、四种应用、判读
  JSON 导入口、单张删除、未定位「放到图中央」、无锚点/无磁偏角明示）
  经 Inspector 新可选 prop photoPanel 挂到第二站实勘总览之下（仅
  local_mode 传入，在线与其他工位零变化）；Editor 加 selPhotoId
  状态、data-pid 标记命中（点击选中、拖动改位置、抬手按锚点回算
  经纬度）、station===2 时在画布内容之上渲染 PhotoMarkers（编号与
  列表一致、已应用带绿点；不进 MapLayers，永不打印/导出）；
  toUpdate 补 photos + geo_anchor；顶栏徽标 v1.7。
- **四种应用**（都是一次 apply 原子写入 + 双向挂钩 verdict.
  applied_feature_id ↔ feature/control.photo_id；改判读自动解钩）：
  植被 → 等级符号圆草稿（半径可调，默认 25 单位）；地物 → 点符号
  落点（建筑物按大小档方形草稿），新地物 surveyed=true（现场实证）；
  道路 → 60 单位（12mm）内最近的道路类线（road/track/footpath，
  等高线等不算）改符号，无则中文提示先画线；设点 → 写 controls：
  起点/终点已有则移动并挂钩、没有则新建，检查点新建（编号可用
  判读值，空则 nextControlCode 自动编号），第三站直接可用。
- **符号库补三档**：405 forest_runnable（白色填充——ISOM 本义）、
  407 undergrowth_slow / 409 undergrowth_difficult（MapDefs 新增
  ug1/ug2 绿竖条纹图案，疏/密两档）进 SURVEY_GROUPS 植被地貌组，
  实勘面板可手画；目录总数 31→34，Landing 两处计数与 prove-welcome
  断言、prove-phase-j 的工具数断言（32→35）同步更新为真实计数。

### 验收实测

- **合成照片**（`scripts/make-photo-fixture.py`，PIL 造图 + 手工拼
  EXIF 字节）：QE Park 49.2418,-123.1126（DMS 有理数手算精确值）、
  朝向 135.5°、2026-11-11 09:41:27；Pillow 独立解析器回读逐字一致
  （lat=49.2418000 lon=-123.1126000）。另有一张只有时间、无 GPS 的
  对照照片。
- **vitest 全量 172/172**（v1.6 的 149 + 新 `scripts/prove-photos.test.tsx`
  23 项）：EXIF 读合成照片与手算值差 <1e-9、无 GPS/HEIC/垃圾输入、
  大端 TIFF 南纬符号；投影——图框分数逐项、锚点中心照片落点与独立
  手算 (267.8, 763.6) 差 <1.5 且与逐字面量重算差 <0.01、正北 100 米
  照片因磁偏角西移至 (249.1, 695.7) 差 <1.5、带校准变换的往返逆投影
  <1e-6 度、无磁偏角拒绝投影；判读规划（六档符号映射、圆草稿半径、
  建筑方形边长、最近道路排除等高线且服从最大距离）；判读 JSON 四类
  解析 + 坏条目报错 + 按名匹配解钩；405 白/407 条纹渲染断言、标记
  只渲染已落位且编号对齐、面板 SSR（列表/四类表单/已应用挂钩显示
  「检查点 35」/未定位落位入口/无锚点提示）、Inspector 第二站挂载
  开关；**第三站断言**：照片设的检查点在图上渲染（cx=420/cy=260）
  且进说明表（code 35 在列）。
- **效果图 2 张并目检 + 像素校验**（proof-station2-photos /
  proof-station3-photos，WeasyPrint 渲染真实组件 SSR 页）：品红标记
  像素聚类质心与手算落点距离 0.5/0.6/0.7 px（GPS 照片标记 =
  (283.3, 779.5) vs 期望 (283.8, 779.6)）；面板列表状态、详情
  （GPS 坐标/朝向 136°/图上位置 267.8, 763.6）齐全；第三站图上
  检查点圆圈 + 说明表「1 35」在位。
- **真实端到端**（`scripts/prove-photos.py`，对组装好的 stage 包
  实跑）：自动登录 → 建图 → 传底图 → 写锚点往返一致 → 上传合成
  照片 201、记录字段齐全 → 原图字节逐字取回 → **脚本内独立 Python
  投影与手算值 (267.8, 763.6) 差 <1.5** → 经全量 PUT 写入落位 +
  植被判读 + 地物挂钩 + 设点判读 + 检查点挂钩，读回全对 → **重启
  服务后照片/判读/锚点/字节全在** → 删照片后图片 404 且元数据清
  → 复制图连照片文件复制且能取回 → 删图连照片目录删、副本目录
  保留 → **真实生成一单（QE 600×600）**：结果带 anchor（中心/
  范围/比例尺与请求一致、磁偏角落在温哥华区间）、监视协程把同一
  anchor 登记进文档且与文档 declination 同步。**ALL PASS（0 警告）**。
- **回归**：prove-local-direct **ALL PASS**（本地直达 + 在线 401
  对照不变）、prove-file-io 模型往返 OK、prove-phase-i-pixels ALL
  PIXEL CHECKS PASSED；在线模式单独实测：照片两端点 404（路由未
  注册）、/auth/me 与 /maps 仍 401。`npm run build` 绿。
- **最终 zip 冷启动冒烟 14/14**（全新目录解压最终 zip → 按 bat 口径
  建 generator-venv 写标记 → 起服）：横幅 v1.7 且含现场照片说明行；
  / 与 /welcome 与编辑深链接 200；自动登录；示例图 28 地物 / 7 检查
  点；/generate/available 为真；示例图 photos=[] 且 geo_anchor=null
  （v1.7 字段在位）；冷包上照片上传 201 → 字节往返一致 → 删除后
  404；发布包 JS 含「本地版 v1.7」徽标与「现场照片修图」面板。

### 诚实边界

- **浏览器本体未实跑**（本机无 headless 浏览器，与各期同一边界）：
  文件多选、标记拖动、面板点击的真浏览器交互未做点击验证——其
  全部计算由 geo/exif 纯函数测试锁定、渲染由 SSR 断言 + 效果图
  目检锁定、端点序列由 prove-photos.py 按 UI 同序实跑通过；标记
  拖动的最终手感需用户真机首开确认。
- **HEIC**：iPhone 默认 HEIC 只识别不解析（EXIF 在 ISOBMFF 盒子里，
  手工解析器未覆盖）——导入后按无 GPS 处理且浏览器可能显示不出，
  面板在检测到 HEIC 时专门弹窗提示，README 写明请用「兼容性」
  格式拍摄或导出 JPEG。PNG/WebP 可导入但通常无 GPS。
- **投影精度**：投影严格复刻引擎的本地平面近似（kx/ky 常数 +
  磁偏角旋转），与底图本身同源同误差；GPS 林下 5–15 m 误差靠
  拖动修正，这是设计内的一等功能。底图若被用户在 OOM 里裁剪或
  在编辑器里大幅校准移动，标记按当前放置矩形跟随（校准变换进
  投影链），但裁剪过的回程图与锚点范围不再对应——README 口径：
  照片修图请在回程对齐后、或直接在生成底图上做。
- **判读是判读不是测量**：照片判读给等级/档位（植被六档、灌木
  高度档、道路三档、地物大小档），不从照片量测高度宽度；点符号
  按 ISOM 标准尺寸绘制，大小档只记入判读（建筑物方形草稿除外，
  其边长随大小档）。道路应用改的是最近一条**已有**道路线，不
  代画新线。
- prove-desc-table.mts 本轮未复跑（本机缺 ts 运行器；该子系统
  本版未改动，vitest 内 prove-desc-picker 已覆盖说明符号路径）；
  Windows 真机双击 start_editor.bat 沿 v1.1 已验证路径未重复实跑
  （bat 本版未改动，照片功能无新增依赖）。
- 换包口径（与前版相同）：新文件夹解压 → 把旧包 data/ 整个拷入
  （照片在 data/photos/ 里，一并带走）→ 双击 start_editor.bat →
  打开 http://localhost:25117 直达上次的图；第二站右侧面板下方
  即「现场照片修图」。
