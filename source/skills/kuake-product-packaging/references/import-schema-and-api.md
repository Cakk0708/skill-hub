# 标准商品导入契约、闲鱼动态类目与 API 速查

本文档汇总 `goofish-product-import/v1` 导入契约、闲鱼动态类目接入、后端接口及批量导出/部署约束。

## 1. 标准导入文档契约（`goofish-product-import/v1`）

系统支持单文件 `.json` 与带本地图片的 `.zip`（根目录固定包含 `manifest.json` + `images/*.jpg`）：

```json
{
  "schemaVersion": "goofish-product-import/v1",
  "generatedAt": "2026-12-01T10:00:00+00:00",
  "source": {
    "provider": "kuake",
    "parentDirFid": "1fd64ecd20904c40b21835d04b49f6a0",
    "parentDirName": "11月10日-短-剧"
  },
  "defaults": {
    "specMode": "single",
    "categoryPreset": "movie_dvd",
    "singlePriceInCent": 199,
    "singleQuantity": 999,
    "autoBindPackages": false
  },
  "summary": {
    "totalScanned": 293,
    "keptProductCount": 261,
    "mergedSeriesCount": 7,
    "skippedDuplicateCount": 5,
    "droppedCount": 14,
    "droppedUnfinishedCount": 2,
    "droppedEpisodeMismatchCount": 12
  },
  "items": [
    {
      "externalKey": "kuake:dir:442c25de211549fd9a241ade982ef382",
      "templateName": "【全76集】百兽传音，予他岁岁安",
      "title": "【全76集已完结】《百兽传音，予他岁岁安》高清完整版",
      "desc": "去敏感词后的商品主描述...",
      "specMode": "single",
      "singlePriceInCent": 199,
      "singleQuantity": 999,
      "categoryPreset": "movie_dvd",
      "images": [
        {
          "sourceType": "file",
          "filePath": "images/442c25de211549fd9a241ade982ef382_enhanced.jpg",
          "widthSize": 1080,
          "heightSize": 1080,
          "major": true,
          "enhanced": true
        }
      ],
      "preview": {
        "episodeNumber": 1,
        "seasonNumber": 1,
        "fileFid": "b62417ff3cb7433d98481ca7475fa0db",
        "fileName": "1.mp4"
      },
      "sourceMeta": {
        "provider": "kuake",
        "kuakeDirFid": "442c25de211549fd9a241ade982ef382",
        "dramaTitle": "百兽传音，予他岁岁安",
        "seriesTitle": "百兽传音，予他岁岁安",
        "episodeCount": 76,
        "isMultiSeason": false,
        "seasonCount": 1,
        "seasonDirs": []
      }
    }
  ]
}
```

- **幂等更新**：导入时以 `externalKey` / `kuakeDirFid` 为幂等键，重复导入同一批次时更新已有记录而非制造重复商品。
- **单图/多图策略**：默认仅打包 1 张改造后的 `1080×1080` 美化主图（`images` 仅 1 项）；如需附带原图，命令行显式追加 `--include-raw-cover`。

---

## 2. 闲鱼动态类目体系（`GoofishPublishCategory`）

不再硬编码单一“游戏充值”类目；遇到新业务品类时，直接从闲鱼发布页抓取类目推荐接口返回的 `itemCatDTO` JSON：

```json
{
  "catId": 200922010,
  "catName": "电影资源/DVD",
  "channelCatId": 126864806,
  "leafId": 692,
  "predictAlgoSourceFrom": "albef_tpp",
  "sugShow": "1",
  "tbCatId": 50000201
}
```

- **自动派生 `itemLabelExtList`**：后端 `normalize_item_cat_dto()` 与 `build_category_label_ext()` 会自动校验必填字段，并基于 `catId`、`channelCatId`、`leafId`、`tbCatId`、`predictAlgoSourceFrom` 自动派生闲鱼发布所需的 `itemLabelExtList`，避免手工拼装出错。
- **内置常用预设**：
  - `movie_dvd`：电影资源/DVD（短剧/漫剧/影视合集默认）
  - `game_recharge`：游戏充值（原有历史预设）
- **新增类目方式**：
  1. 后台管理界面「适配表单 → 粘贴闲鱼类目 JSON」保存为新预设；
  2. 或调用 `POST /api/bdm/goofish/publish/categories/` 落库后再在导出命令中通过 `--category-preset <code>` 指定。

---

## 3. 核心管理命令与后端 API 速查

### 全量并发导出命令

```bash
python manage.py export_kuake_import_bundle \
  --parent-fid <FID> \
  --parent-name "<目录名称>" \
  --output-dir ../../.cache/<batch_slug> \
  --batch-size 30 \
  --price-yuan 1.99 \
  --quantity 999 \
  --category-preset movie_dvd \
  --theme auto \
  --workers 8
```

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--parent-fid` | 必填 | 夸克父目录 FID |
| `--parent-name` | `11月10日-短-剧` | 报告与清单中的源目录名称 |
| `--output-dir` | 必填 | 产物输出目录（推荐 `.cache/<batch_slug>`） |
| `--batch-size` | `30` | 单个 ZIP 容纳的商品条数（建议 25~35，确保单包 5~10 MB） |
| `--price-yuan` | `1.99` | 单一规格默认一口价（元） |
| `--quantity` | `999` | 单一规格默认库存 |
| `--category-preset` | `movie_dvd` | 闲鱼类目预设编码 |
| `--theme` | `auto` | 主图主题：`auto` / `cinema_gold` / `warm_coral` |
| `--include-raw-cover` | `False` | 传入时把原封面作为第 2 张图一并打包 |
| `--workers` | `6` | 并发扫描与主图渲染线程数 |
| `--limit` | `0` | 限制扫描目录数，0 表示全量不限制（调试抽样可设为 10） |

### 后端核心接口

| 能力 | Method & Path | 说明 |
|---|---|---|
| 导入预检 | `POST /api/bdm/goofish/publish/templates/import/preview/` | 上传 `.json` 或 `.zip` 返回结构化校验结果，不写库 |
| 执行导入 | `POST /api/bdm/goofish/publish/templates/import/execute/` | 幂等写入 `KuakeResource`、`GoofishImageAsset`、`GoofishPublishTemplate` |
| 闲鱼类目管理 | `GET/POST /api/bdm/goofish/publish/categories/` | 查询/新增动态闲鱼类目预设 |
| 夸克目录浏览 | `GET /api/bdm/kuake/folders/` | 浏览夸克目录及已入库状态 |
| 夸克解析导出 | `POST /api/bdm/kuake/folders/parse/` | 在线解析指定目录并可选直接下载 ZIP |
| 第 1 集试看链接 | `POST /api/bdm/kuake/resources/<pk>/preview/share/` | **仅传入 `preview_episode_fid`** 生成独立公开试看分享链接 |
| 第 1 集流式播放 | `GET /api/bdm/kuake/resources/<pk>/preview/stream/` | 签发短期令牌并透传 HTTP `Range`，支持后台播放器拖动试看 |

---

## 4. 线上导入体积与 Nginx 约束

- 生产入口配置（`deploy/nginx/duolingo-edge.conf`）须确保：
  - `client_max_body_size 50m;`（覆盖默认 1 MB 限制，防止上传 ZIP 报 `413 Request Entity Too Large`）；
  - `/api/` 反向代理 `proxy_read_timeout 180s;` / `proxy_send_timeout 180s;`（保障 30 条含图片去重落库的批量导入不超时）。
- 导出时仍保持每批 30 条（单包 ~5~10 MB），为线上网络抖动留足余量并方便分批断点续传。
