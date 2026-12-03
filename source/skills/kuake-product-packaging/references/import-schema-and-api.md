# 标准商品导入契约、闲鱼动态类目、新品类接入与 API 速查

本文档汇总 `goofish-product-import/v1` 导入契约、闲鱼类目（含纯渠道类目）、新增产品大分类接入清单及批量导出/部署约束。

## 1. 标准导入文档契约（`goofish-product-import/v1`）

系统支持单文件 `.json` 与带本地图片的 `.zip`（根目录固定包含 `manifest.json` + `images/*.jpg`）：

```json
{
  "schemaVersion": "goofish-product-import/v1",
  "generatedAt": "2026-12-03T02:00:00+00:00",
  "source": {
    "provider": "kuake",
    "resourceType": "textbook_pdf",
    "parentDirFid": "ed8d3f39c46e4927818ab561f1556d21",
    "parentDirName": "教材PDF合集"
  },
  "defaults": {
    "specMode": "single",
    "productCategory": "textbook_pdf",
    "categoryPreset": "electronic_materials",
    "singlePriceInCent": 68,
    "singleQuantity": 999,
    "autoBindPackages": false
  },
  "summary": {
    "totalScanned": 112,
    "keptProductCount": 109,
    "totalPdfCount": 1537,
    "mergedSeriesCount": 0,
    "skippedDuplicateCount": 1,
    "droppedCount": 3
  },
  "items": [
    {
      "externalKey": "kuake:dir:b2ab9be9ff984f449bb4fff4abed8a62",
      "templateName": "【一年级上下全册·8册PDF】状元大考卷（语文/数学）",
      "productCategory": "textbook_pdf",
      "title": "【高清PDF可打印】一年级上下全册《状元大考卷》全套8册电子版（语文/数学）",
      "desc": "去敏感词后的商品主描述（首行即标题，含亮点与完整收录清单）...",
      "titleDescSeparate": false,
      "specMode": "single",
      "singlePriceInCent": 68,
      "singleQuantity": 999,
      "categoryPreset": "electronic_materials",
      "images": [
        {
          "sourceType": "file",
          "filePath": "images/b2ab9be9ff984f449bb4fff4abed8a62_enhanced.jpg",
          "widthSize": 1080,
          "heightSize": 1080,
          "major": true,
          "enhanced": true
        }
      ],
      "preview": {
        "episodeNumber": 1,
        "seasonNumber": 1,
        "fileFid": "4aac289d97a44b198b5f17c45a55ea8b",
        "fileName": "状元大考卷一年级上册数学北师版.pdf",
        "fileSize": 95704221
      },
      "sourceMeta": {
        "provider": "kuake",
        "resourceType": "textbook_pdf",
        "kuakeDirFid": "b2ab9be9ff984f449bb4fff4abed8a62",
        "seriesTitle": "状元大考卷",
        "episodeCount": 8,
        "isMultiSeason": false
      }
    }
  ]
}
```

- **幂等更新**：以 `externalKey` / `kuakeDirFid` 为幂等键，重复导入同一批次时更新已有记录而非制造重复商品。
- **`productCategory` 与 `resourceType` 协同**：导入引擎会按 `options.productCategory → item.productCategory → defaults.productCategory → categoryPreset/sourceMeta.resourceType` 自动推断大分类，并将 `sourceMeta.resourceType` 写入 `KuakeResource.resource_type`。

---

## 2. 闲鱼类目体系（支持传统类目与纯渠道类目）

`utils/goofish/publish.py` 中的 `normalize_item_cat_dto()` 与 `build_category_label_ext()` 仅强制要求 `catId`、`catName`、`channelCatId` 三个字段；`leafId` 与 `tbCatId` 为可选字段（纯渠道类目如「电子资料」无 `leafId` 且 `itemLabelExtList[0].tbCatId` 为 `None`）。

### 已内置预设（`DEFAULT_CATEGORY_PRESETS`）

| 编码（`code`） | 名称 | `catId` | `channelCatId` | `leafId` | `tbCatId` | 适用业务 |
|---|---|---|---|---|---|---|
| `game_recharge` | 游戏充值 | `50025461` | `201406806` | `1831` | `127486004` | Duolingo 等虚拟充值 |
| `movie_dvd` | 电影资源/DVD | `200922010` | `126864806` | `692` | `50000201` | 短剧 / 漫剧 / 影视合集 |
| `electronic_materials` | 电子资料 | `50023914` | `202036301` | *(无)* | `null` | 教材教辅 PDF / 电子笔记 / 题库 |

### 从闲鱼抓包新增类目方式
- 可直接粘贴 `mtop.taobao.idle.kgraph.pc.property.recommend` 返回的 `valuesList` 对应项（或 `idleitem.publish` 中的 `itemCatDTO`）；
- 动态录入：后台管理端或 `POST /BDM/product/publish-categories`；
- 沉淀为内置预设：追加到 `backend/server/utils/goofish/publish.py` 的 `DEFAULT_CATEGORY_PRESETS`。

---

## 3. 新增第 N 个商品大分类的后端接入清单

当接入全新夸克虚拟品类（如网课视频、考公资料、PPT 模板等）时，按以下 6 步闭环接入：

1. **大分类枚举**：在 `backend/server/apps/BDM/goofish/publish_enums.py` 的 `Choices.ProductCategory` 新增枚举项；
2. **数据库迁移**：执行 `python manage.py makemigrations BDM` 生成 schema migration；
3. **类目预设**：在 `backend/server/utils/goofish/publish.py` 新增内置预设（或入库动态类目）；
4. **导入推断**：在 `backend/server/apps/BDM/goofish/template_import_services.py` 的 `_resolve_import_product_category()` 补充按 `categoryPreset` / `resourceType` 的自动推断；
5. **解析与主图**：新增品类解析模块与主图模板（复用海报增强或书封卡片），并在 `services.py` 与 `export_kuake_import_bundle.py` 的 `--mode` 注册入口；
6. **回归测试**：在 `backend/server/apps/BDM/tests/test_kuake_template_import.py` 补齐「预设查询 → 目录解析 → 主图校验 → ZIP 导入 → 发布快照构造」端到端测试。

---

## 4. 核心管理命令与夸克/后端 API 速查

### 全量并发导出命令

```bash
python manage.py export_kuake_import_bundle \
  --mode <short_drama|textbook_pdf> \
  --parent-fid <FID> \
  --parent-name "<目录名称>" \
  --output-dir ../../.cache/<batch_slug> \
  --batch-size 30 \
  --price-yuan <价格> \
  --quantity 999 \
  --category-preset <movie_dvd|electronic_materials|...> \
  --theme auto \
  --workers 8
```

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--mode` | `short_drama` | 打包模式：`short_drama`（短剧） / `textbook_pdf`（教材PDF） |
| `--parent-fid` | 必填 | 夸克根父目录 FID |
| `--parent-name` | `11月10日-短-剧` | 报告与清单中的源目录名称 |
| `--output-dir` | 必填 | 产物输出目录（推荐 `.cache/<batch_slug>`） |
| `--batch-size` | `30` | 单个 ZIP 容纳的商品条数（建议 25~35，单包 3~10 MB） |
| `--price-yuan` | `1.99` | 单一规格默认一口价（元，如教材设为 `0.68`） |
| `--quantity` | `999` | 单一规格默认库存 |
| `--category-preset` | `movie_dvd` | 闲鱼类目预设编码（如 `movie_dvd` / `electronic_materials`） |
| `--theme` | `auto` | 主图主题：`auto` / 短剧(`cinema_gold`/`warm_coral`) / 教材(`academy_navy`/`emerald_scholar`/`crimson_exam`) |
| `--skip-series-fid` | `[]` | 教材模式下需略过的一级系列目录 FID（可重复传多次） |
| `--include-raw-cover` | `False` | 短剧模式传入时把原封面作为第 2 张图一并打包 |
| `--workers` | `6` | 并发扫描与主图渲染线程数 |
| `--limit` | `0` | 限制扫描目录数，0 表示全量不限制 |

### 夸克网盘文件治理服务（`utils/kuake`）

| 能力 | 方法 | 说明 |
|---|---|---|
| 全量分页列表 | `KuakeService.list_all_files(pdir_fid, size=100)` | 严禁只拉第 1 页 |
| 重命名文件/目录 | `KuakeService.rename_file(fid, file_name)` | 广告字样清洗 |
| 新建文件夹 | `KuakeService.create_folder(pdir_fid, file_name)` | 平铺目录拆分重建 |
| 移动文件/目录 | `KuakeService.move_files(filelist, to_pdir_fid)` | 文件归位到年级子目录 |
| 删除文件/目录 | `KuakeService.delete_files(filelist)` | 清理确认重复副本 |
| 创建独立分享 | `KuakeService.share_files(fid_list, ...)` | 试用链接仅传单文件 `preview_episode_fid` |

### 线上导入体积与 Nginx 约束
- 生产入口配置（`deploy/nginx/duolingo-edge.conf`）须确保 `client_max_body_size 50m;` 与 `proxy_read_timeout 180s;` / `proxy_send_timeout 180s;`。
- 导出默认每批 30 条（单包 3~10 MB），便于线上分批导入与断点续传。
