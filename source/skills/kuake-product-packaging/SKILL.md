---
name: kuake-product-packaging
description: 将夸克网盘中的短剧、漫剧、教材教辅 PDF、课程或电子资料等虚拟资源目录批量治理并打包为可直接上架闲鱼的标准商品模板导入包（goofish-product-import/v1）。当用户要求扫描/体检夸克目录、清洗文件名广告/重复副本、按年级或结构拆分重组网盘目录、清洗未完结/缺集/空目录、合并多季合集、提取第1集/首册试用、批量生成或改造 1080×1080 高转化商品主图、新增闲鱼类目与商品大分类，或导出供线上上传的分批 ZIP/JSON 导入包时触发。
---

# 夸克网盘多品类资源商品化打包（`kuake-product-packaging`）

本技能沉淀了一套从夸克网盘原始资源目录到闲鱼线上可导入标准商品包（`goofish-product-import/v1`）的端到端 SOP，原生支持多品类打包模式：

| 模式（`--mode`） | 商品大分类（`productCategory`） | 默认闲鱼类目（`categoryPreset`） | 目录粒度 | 试看/试用 | 主图路线 |
|---|---|---|---|---|---|
| `short_drama`（短剧/漫剧/影视） | `short_drama`（短剧） | `movie_dvd`（电影资源/DVD） | 父目录 → 1 层剧目子目录（支持多季合并） | 第 1 集视频文件 | 基于原海报 9 层增强（`cinema_gold`/`warm_coral`） |
| `textbook_pdf`（教材/教辅/电子资料 PDF） | `textbook_pdf`（教材PDF） | `electronic_materials`（电子资料） | 根目录 → 一级系列 → 二级年级目录 | 自然排序第 1 个 PDF | 纯视觉 3D 书封卡片（`academy_navy`/`emerald_scholar`/`crimson_exam`） |
| 扩展新品类（课程/模板/考公等） | 按需新增枚举 + Migration | 复用或抓取 `itemCatDTO` 新增预设 | 按业务自定义层级 | 单文件试看/试用 | 复用海报增强或程序化书封模板 |

---

## 核心原则

1. **先只读体检、再口径对齐、后治理跑批**：严禁跳过只读全量体检直接修改网盘或批量导出。
2. **网盘写操作必须可审计、可回滚**：涉及 `rename_file` / `delete_files` / `create_folder` / `move_files` 时，先只读扫描确认零重名冲突、取得用户授权、单条试跑成功后再并发跑批并复扫核验。
3. **数据纯净优先**：短剧严格按「未完结/集数不符放弃 → 重复略过 → 多季合并」顺序执行；教材/资料严格执行「去广告词 → 去重复副本 → 目录按年级归整 → 空目录与排除系列过滤」。
4. **视觉必须肉眼复验**：每次批量渲染 `1080×1080` 主图后，必须抽检代表性成品图并亲自打开查看，杜绝缺字方块、标题套娃、文字贴边压线与闲鱼风控违禁词。
5. **交付即上线可用**：默认按批次拆分为轻量 ZIP（每批 30 条，单包 3~10 MB），且全部批次须经内存数据库校验 `errors=0` 后再交付。

---

## 7 阶段标准作业流程（Runbook）

### 阶段 1：只读全量体检

给定目标夸克根目录 `fid` 后，先按品类模式执行只读全量分页扫描：

```bash
cd backend/server && \
DJANGO_SETTINGS_MODULE=config.test_settings \
uv run --no-project --python 3.12 --with-requirements requirements-dev.txt \
python <skill_dir>/scripts/audit_kuake_folder.py scan \
  --mode <short_drama|textbook_pdf> \
  --parent-fid <PARENT_FID>
```

按品类向用户清晰汇报体检结果：

- **短剧/影视模式（`short_drama`）**：
  - 子目录总数与格式分布（格式 A `metadata.json` / 格式 B `详细简介.txt` / 降级格式 C `0.jpg`）；
  - 缺封面图、缺原生剧情简介的具体目录清单；
  - 未完结与集数不一致将被放弃的目录清单（标明期望集数 vs 实际视频数）；
  - 重复剧目略过清单、多季合集自动合并分组清单、预计有效商品数与缺第 1 集情况。
- **教材/资料 PDF 模式（`textbook_pdf`）**：
  - 一级系列总数、二级年级目录总数、总 PDF 数量与体积、非 PDF 或极小异常文件检查；
  - 结构异常分布：哪些是标准「系列 → 年级子目录」、哪些是**平铺无子目录**、哪些是 **0 文件空目录**；
  - 文件名广告字样分布（如 `【公众号：...】`、`【耗时整理...】`）、清洗后是否产生同目录重名冲突；
  - 同目录同字节大小重复副本（如带 `(1)`）清单、预计可产出有效商品数及示例目录的「首册试用 PDF」核对。

详细识别与清洗规则见 [`references/cleaning-and-merge-rules.md`](references/cleaning-and-merge-rules.md)。

### 阶段 2：对齐业务参数、治理动作与闲鱼类目

在执行任何网盘写操作或跑批前，与用户逐项确认：

1. **网盘源文件治理范围**（资料/PDF 类常见）：
   - 是否授权批量重命名清除文件名中的广告字样；
   - 同目录重复副本是否删除仅保留 1 份；
   - 平铺目录是否按年级/分类新建子目录并移动归整，以及哪些系列需要整组略过（`--skip-series-fid`）。
2. **商品大分类与闲鱼类目**：
   - 确认目标 `productCategory`（`short_drama` / `textbook_pdf` / 新增分类）与闲鱼类目预设 `categoryPreset`（`movie_dvd` / `electronic_materials` / 新增类目）；
   - 如为新品类，请用户提供闲鱼发布页抓包（`mtop.taobao.idle.kgraph.pc.property.recommend` 或 `idleitem.publish` 中的类目对象），注意纯渠道类目（如「电子资料」）允许无 `leafId` 且 `tbCatId` 为 `null`。
3. **价格、库存与主图方案**：
   - 单规格一口价（短剧默认 `¥1.99`、教材 PDF 示例 `¥0.68`）与默认库存（`999`）；
   - 有原始海报封面时走 9 层增强主图（`auto` 路由 `cinema_gold`/`warm_coral`）；无原始封面图时走纯视觉 3D 书封模板（`auto` 路由 `academy_navy`/`emerald_scholar`/`crimson_exam`）。
4. **导出产物位置**：默认输出到项目根目录 `.cache/<batch_slug>/`（已被 `.gitignore` 忽略）。

类目接入、导入契约与新品类开发清单详见 [`references/import-schema-and-api.md`](references/import-schema-and-api.md)。

### 阶段 3：前置准备（按品类二选一）

- **短剧模式 — 缺失简介构思与确认**：
  - 对缺原生简介但视频与封面完备的目录，构思 80~150 字无风控敏感词的剧情简介；
  - **必须先发给用户审核确认**后再注入 `DEFAULT_CONCEIVED_DESCRIPTIONS` 或 `custom_descriptions`，严禁擅自编造直接交付。
- **教材/资料模式 — 网盘源文件治理与新品类接入**：
  - **广告清洗**：用 `KuakeService.rename_file()` 先试跑 1 条确认接口返回 `ok=True`，再温和并发（`workers=4`，带退避重试）全量重命名；
  - **重复副本删除**：用 `KuakeService.delete_files()` 幂等删除经确认的重复副本；
  - **平铺目录拆分**：用 `KuakeService.create_folder()` + `KuakeService.move_files()` 按年级/子类别归位，并复扫确认残留平铺文件为 0；
  - **新品类/新类目落码**：如需新增大分类或闲鱼内置类目，补齐 `publish_enums.py`、`utils/goofish/publish.py`、Django Migration 与单元测试后再跑批。

### 阶段 4：并发全量清洗、作图与分包导出

规则与前置治理确认无误后，调用管理命令执行全量并发跑批：

```bash
# 短剧/影视模式示例
cd backend/server && \
DJANGO_SETTINGS_MODULE=config.test_settings \
uv run --no-project --python 3.12 --with-requirements requirements-dev.txt \
python manage.py export_kuake_import_bundle \
  --mode short_drama \
  --parent-fid <PARENT_FID> \
  --parent-name "<目录名称>" \
  --output-dir ../../.cache/<batch_slug> \
  --batch-size 30 \
  --price-yuan 1.99 \
  --quantity 999 \
  --category-preset movie_dvd \
  --theme auto \
  --workers 8

# 教材/教辅 PDF 模式示例
cd backend/server && \
DJANGO_SETTINGS_MODULE=config.test_settings \
uv run --no-project --python 3.12 --with-requirements requirements-dev.txt \
python manage.py export_kuake_import_bundle \
  --mode textbook_pdf \
  --parent-fid <PARENT_FID> \
  --parent-name "教材PDF合集" \
  --skip-series-fid <可选略过系列FID> \
  --output-dir ../../.cache/<batch_slug> \
  --batch-size 30 \
  --price-yuan 0.68 \
  --quantity 999 \
  --category-preset electronic_materials \
  --theme auto \
  --workers 8
```

产物目录结构：
- `batches/batch_01.zip` ~ `batch_NN.zip`：线上「商品库 → 导入模板」可直接上传的标准分批导入包；
- `images/`：全部 `1080×1080` 成品主图落盘副本，便于抽检与复用；
- `manifest_all.json`：全量未拆分主清单；
- `report.md`：包含统计汇总、略过/放弃清单与全部商品明细的报告。

### 阶段 5：自动化校验 + 强制视觉复验

导出完成后，**必须连续通过以下两道关卡**才允许向用户宣告完成：

1. **全量导入包自动校验**（在内存数据库逐包跑 `validate_import_document`）：
   ```bash
   cd backend/server && \
   DJANGO_SETTINGS_MODULE=config.test_settings \
   uv run --no-project --python 3.12 --with-requirements requirements-dev.txt \
   python <skill_dir>/scripts/audit_kuake_folder.py validate --bundle-dir ../../.cache/<batch_slug>
   ```
   必须满足：全部批次 `errors = 0`、`missing_preview = 0`、`missing_image = 0`、单包体积低于 Nginx 限制（默认 45 MB）。

2. **成品主图肉眼视觉复验（强制）**：
   从 `.cache/<batch_slug>/images/` 中至少抽检 **3~4 张代表性成品图**，使用图像读取工具亲自逐张检查：
   - 短剧覆盖：暗金单季、多季合集、暖光甜宠、长剧名/补全简介；
   - 教材 PDF 覆盖：名卷朱砂金、学院深蓝金、书香墨绿金、长品牌名、单册与超大册数合集（如 50+ 册）；
   - 必查项：无缺字方块（无 `☒`/`□`）、标题无括号/书名号套娃、无文字贴边/压边框线、必留痛点胶囊工整不截断、全图无闲鱼风控违禁词。

主图规范与避坑细则见 [`references/cover-design-spec.md`](references/cover-design-spec.md)。

### 阶段 6：代码回归验证（如有代码或迁移变更）

若本次任务新增了品类解析器、主图渲染器、枚举/类目或数据库迁移，必须执行 Django 单元测试与迁移检查（`pytest apps/BDM/tests/test_kuake_template_import.py utils/goofish/tests/`），确保全绿后再交付。

### 阶段 7：交付汇总与上线指引

向用户汇报：
- 网盘治理结果（重命名数、去重删除数、目录拆分数）与扫描 → 有效商品 → 略过/放弃的完整漏斗统计；
- `report.md` 与 `batches/batch_01.zip` ~ `batch_NN.zip` 路径清单及单包体积；
- 线上导入提示：若本次含代码/迁移变更，先部署上线并执行 `python manage.py migrate`；再打开后台「商品库 → 导入模板」，逐个上传分批 ZIP，先「预检」确认 0 错误后再「执行导入」；导入后可在商品列表直接点试看/试用或复制独立试用链接。

---

## 防踩坑红线清单（硬性约束）

- **严禁只拉第 1 页文件**：夸克单页最多 100 项，超过 100 文件的目录常有文件落在第 2 页，**必须统一使用 `list_all_files` 全量分页拉取**。
- **严禁跳过重名预检直接批量重命名**：清理文件名广告词前，必须先在内存模拟同目录清洗结果，确认 0 重名冲突后再执行 `rename_file`。
- **严禁颠倒短剧清洗流水线顺序**：短剧必须严格按 `未完结/集数不符放弃 → 重复略过 → 多季合并` 顺序执行；不可先合并再校验。
- **严禁在 Pillow 主图中依赖字体渲染特殊 Unicode 符号**：中文字体普遍缺少 `▶`、`★`、`✔` 等字形（会渲染为缺字方块 `☒`），所有图标/圆点一律使用 `ImageDraw.polygon()` / `ellipse()` 矢量绘制。
- **严禁按截断后的样本列表长度判断是否显示“更多”行**：书封预览框的展示行数必须按真实总文件数 `pdf_count` 计算（而非 `len(sample_pdf_names)`），否则会多画一行导致提示文字压到底边线。
- **严禁把完整商品标题直接传给主图渲染器**：必须传入纯净 `dramaTitle` / `seriesTitle` / `seriesName`，防止书名号或 `【...】` 套娃。
- **严禁文案或主图残留闲鱼敏感词**：所有输出文本必须经 `sanitize_copy_text` 过滤“夸克 / 网盘 / 百度 / 微信 / VX / 免费”等高风控词。
- **严禁把全集/整目录 `fid` 传入试看/试用分享接口**：试看分享只能传入 `preview_episode_fid`（单个第 1 集视频或第 1 册 PDF），严防付费全套资源泄露。
- **严禁把大批量商品打包成单个超百 MB ZIP**：按 30 条/包拆分，单包控制在 3~10 MB（远低于生产 Nginx `client_max_body_size 50m`）。
