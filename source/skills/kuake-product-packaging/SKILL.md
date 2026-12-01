---
name: kuake-product-packaging
description: 将夸克网盘中的短剧、漫剧、课程或影视合集等虚拟资源目录批量打包为可直接上架闲鱼的标准商品模板导入包（goofish-product-import/v1）。当用户要求扫描/体检夸克目录、清洗未完结/缺集/重复资源、合并多季合集、提取第1集试看、批量改造 1080×1080 高转化商品主图，或导出供线上环境上传的分批 ZIP/JSON 商品导入包时触发。
---

# 夸克网盘资源商品化打包（`kuake-product-packaging`）

本技能沉淀了一套从夸克网盘原始资源目录到闲鱼线上可导入标准商品包的 6 阶段端到端 SOP，适用于短剧、漫剧、视频课程、影视合集等虚拟商品批量化上架场景。

## 核心原则

1. **先体检、再对齐、后跑批**：严禁跳过只读全量体检直接批量导出或入库。
2. **数据纯净优先**：严格按固定顺序清洗（未完结/集数不符放弃 → 重复略过 → 多季合并），宁缺毋滥。
3. **视觉必须肉眼复验**：每次批量渲染主图后，必须抽检代表性成品图并亲自打开查看，杜绝缺字方块、标题套娃、人物遮挡与违禁词。
4. **交付即上线可用**：默认按批次拆分为轻量 ZIP（每批 30 条，单包 5~10 MB），且全部批次须经内存数据库校验 `errors=0` 后再交付。

---

## 6 阶段标准作业流程（Runbook）

### 阶段 1：只读全量体检

给定目标夸克父目录 `fid` 后，先执行只读扫描脚本，全面摸清目录结构与异常分布：

```bash
cd backend/server && \
DJANGO_SETTINGS_MODULE=config.test_settings \
uv run --no-project --python 3.12 --with-requirements requirements-dev.txt \
python <skill_dir>/scripts/audit_kuake_folder.py scan --parent-fid <PARENT_FID>
```

向用户清晰汇报以下 6 项体检结果：
- 目录总数与格式分布（格式 A `metadata.json` / 格式 B `详细简介.txt` / 降级格式 C `0.jpg`）；
- 缺封面图、缺剧情简介的具体目录清单；
- **未完结**与**集数不一致**将被放弃的目录清单（标明期望集数 vs 实际视频文件数）；
- **重复剧目**将被略过的清单（标明保留项与略过项）；
- **多季合集**自动合并分组清单（标明合并季数、总集数与试看季）；
- 预计最终产出有效商品数及是否存在缺第 1 集的目录。

详细识别与清洗规则见 [`references/cleaning-and-merge-rules.md`](references/cleaning-and-merge-rules.md)。

### 阶段 2：对齐业务参数与闲鱼类目

在跑批前与用户逐项确认本次打包口径：
- **闲鱼商品类目**：确认复用已有类目预设（短剧/影视默认 `movie_dvd` = `电影资源/DVD`），或让用户粘贴闲鱼发布页抓包得到的原始 `itemCatDTO` JSON 沉淀为动态类目（`GoofishPublishCategory`，自动派生 `itemLabelExtList`）；
- **规格与价格**：是否使用单一规格一口价（默认 `¥1.99`，库存 `999`）及商品默认发货/售后口径；
- **主图改造要求**：确认主图主题策略（`auto` 自动路由 `cinema_gold`/`warm_coral`）、是否仅保留美化主图（默认不附带原始封面）、痛点卖点胶囊（短剧默认强制保留 `超清无水印` + 亮金高亮 `无广告`，其他品类可按需调整）；
- **导出产物位置**：默认输出到项目根目录 `.cache/<batch_slug>/`（已被 `.gitignore` 忽略，避免污染 Git 仓库）。

类目接入、导入契约与命令参数详见 [`references/import-schema-and-api.md`](references/import-schema-and-api.md)。

### 阶段 3：缺失简介构思与确认

- 若体检发现存在**缺少简介**但视频与封面完备的有效目录，根据剧名、主演、集数与题材构思一段 80~150 字、不含闲鱼风控敏感词的剧情简介；
- **必须先将拟定的简介文本列表发给用户审核确认**，确认后再写入解析器（`DEFAULT_CONCEIVED_DESCRIPTIONS`）或通过自定义描述字典注入，严禁未经确认擅自编造并直接交付。

### 阶段 4：并发全量清洗、作图与分包导出

规则与文案确认无误后，调用管理命令执行全量并发跑批：

```bash
cd backend/server && \
DJANGO_SETTINGS_MODULE=config.test_settings \
uv run --no-project --python 3.12 --with-requirements requirements-dev.txt \
python manage.py export_kuake_import_bundle \
  --parent-fid <PARENT_FID> \
  --parent-name "<目录名称>" \
  --output-dir ../../.cache/<batch_slug> \
  --batch-size 30 \
  --price-yuan 1.99 \
  --quantity 999 \
  --category-preset movie_dvd \
  --theme auto \
  --workers 8
```

产物目录结构：
- `batches/batch_01.zip` ~ `batch_NN.zip`：线上「商品库 → 导入模板」可直接上传的标准分批导入包；
- `images/`：全部 `1080×1080` 美化主图落盘副本，便于抽检与复用；
- `manifest_all.json`：全量未拆分主清单；
- `report.md`：包含统计汇总、多季合并、重复略过、校验放弃及全部商品明细的报告。

### 阶段 5：自动化校验 + 强制视觉复验

导出完成后，**必须连续通过以下两道关卡**才允许向用户宣告完成：

1. **全量导入包自动校验**（在内存数据库逐包跑 `validate_import_document`）：
   ```bash
   cd backend/server && \
   DJANGO_SETTINGS_MODULE=config.test_settings \
   uv run --no-project --python 3.12 --with-requirements requirements-dev.txt \
   python <skill_dir>/scripts/audit_kuake_folder.py validate --bundle-dir ../../.cache/<batch_slug>
   ```
   必须满足：全部批次 `errors = 0`、`missing_preview = 0`、单包体积低于 Nginx 限制（默认 50 MB）。

2. **成品主图肉眼视觉复验（强制）**：
   从 `.cache/<batch_slug>/images/` 中至少抽检 **3~4 张代表性成品图**（覆盖：暗金单季、多季合集、暖光甜宠、长剧名/无简介补全），使用图像读取工具亲自逐张检查：
   - 图标与文字无缺字方块（无 `☒` / `□`）；
   - 底部主标题纯净无书名号或括号套娃（如避免 `《【全76集】《...》》`）；
   - 人物主体清晰居中无遮挡，顶/底遮罩过渡自然；
   - 必留痛点胶囊（`超清无水印` + 亮金 `无广告`）位置工整不截断；
   - 全图无闲鱼风控违禁词。

主图九层规范与调优细则见 [`references/cover-design-spec.md`](references/cover-design-spec.md)。

### 阶段 6：交付汇总与上线指引

向用户汇报：
- 本次扫描 → 有效商品 → 多季合并 → 去重略过 → 校验放弃的完整漏斗统计；
- `report.md` 与 `batches/batch_01.zip` ~ `batch_NN.zip` 路径清单及单包体积；
- 线上导入提示：打开后台「商品库 → 导入模板」，逐个上传 `batch_01.zip` ~ `batch_NN.zip`，先点「预检」确认 0 错误后再点「执行导入」；导入后可在商品列表直接点「试看第1集」或「复制第1集试看链接」。

---

## 防踩坑红线清单（硬性约束）

- **严禁只拉第 1 页文件**：夸克单页最多 100 项，超过 100 集的剧目其 `metadata.json`、`简介.txt`、`封面.jpg` 常落在第 2 页，**必须统一使用 `list_all_files` 全量分页拉取**。
- **严禁颠倒清洗流水线顺序**：必须严格按 `未完结/集数不符放弃 → 重复略过 → 多季合并` 顺序执行；若先合并再校验，残缺季（例如第 3 季少 1 集）会污染正常季。
- **严禁在 Pillow 主图中依赖字体渲染特殊 Unicode 符号**：中文字体普遍缺少 `▶` 等几何符号字形（会渲染为缺字方块 `☒`），装饰图标一律用 `ImageDraw.polygon()` 等矢量方式绘制。
- **严禁把完整商品标题直接传给主图渲染器**：必须传入纯净 `dramaTitle` / `seriesTitle`，严防底部剧名出现双重书名号或 `【全XX集】` 前缀嵌套。
- **严禁文案或主图残留闲鱼敏感词**：必须经 `sanitize_copy_text` 过滤“夸克 / 网盘 / 百度 / 微信 / VX / 免费”等高风控词。
- **严禁把全集目录 `fid` 传入试看分享接口**：试看分享只能传入 `preview_episode_fid`（单文件第 1 集），严防付费全集泄露。
- **严禁把大批量商品打包成单个超百 MB ZIP**：Nginx 默认 `client_max_body_size` 仅 1 MB（本项目生产配置已调至 `50m`），导出时必须按 30 条/包拆分，单包控制在 5~10 MB。
