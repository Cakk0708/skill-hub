# Skill Hub Studio UI 设计说明与规范文档

本目录存放 **Skill Hub Studio**（基于跨平台 Wails 开源编辑器 **Quillite Markdown / 轻阅 Markdown** 二次开发，MIT 协议）的 UI 视觉设计稿与交互规范，作为后续 `frontend/` 二开与 `backend/` Python CLI 接口改造的唯一视觉基准。

---

## 1. 设计稿文件索引

| 文件名 | 平台尺寸 | 说明 |
| :--- | :--- | :--- |
| `skill-hub-studio.pen` | Desktop `1440 × 900` | 基于 Quillite Markdown (Go + Wails) 桌面壳改造的全生命周期页面矩阵（含公共组件库与 A/B/C/D 四类共 8 个页面及交互状态） |

> **工具约定**：所有 `.pen` 文件必须且仅能通过 **Pen (Pencil MCP)** 打开、查阅与动态重绘更新，严禁使用文本工具直接编辑物理 `.pen` 文件，且默认不导出验证 PNG 图片。

---

## 2. 二次开发边界划分（Quillite 底座复用 vs Skill Hub 新增）

结合 `liuhang798/quillite-markdown`（Go + Wails v2 + Vite + CodeMirror 6 + Marked/Turndown + Mermaid 11，MIT 协议）的原生能力，二开边界划分如下：

- **100% 复用 Quillite Markdown 原生底座能力（零重造编辑器）**：
  - **Wails v2 (Go) 跨平台桌面宿主**：原生覆盖 macOS / Windows / Linux，秒级编译构建，内置文件打开/保存与快捷键系统（`Cmd+S` / `Ctrl+S`）。
  - **CodeMirror 6 + 即时渲染/分栏预览核心**：原生支持阅读模式、实时编辑、分栏预览、大纲导航、代码高亮，且**原生内置 Mermaid 11 渲染**（可直接可视化预览 `docs-flow` 技能产出的时序图与流程图）。
- **Skill Hub 二开新增专属模块**：
  - **Wails Go 轻量桥接层（`internal/skillhub/`）**：
    1. 子进程调用 `../backend/main.py <subcmd> --json` 与 Python 同步核心通信；
    2. 封装 `os/exec` 轻量 Git 命令（`status / diff / commit / pull / push`）驱动 `C02` 左侧 Git 版本提交侧栏；
    3. 基于 Go `fsnotify`（或保存回调）实现「保存即同步」自动增量刷新 `copy` 模式源端副本。
  - **全局顶栏同步状态区**：常驻 `status / doctor` 健康汇总胶囊、`保存即同步` 开关、`预览变更` 与 `立即同步` 按钮。
  - **左侧活动栏扩展 3 个专属业务视图 + 1 个轻量 Git 提交栏**：
    1. **环境与工作区初始化（A 类）**：绑定本机 `.env` 项目目录映射、检测 `backend/.venv` Python 引擎、管理全局 Provider 注册表。
    2. **项目技能与规则装配（B 类）**：支持「单项目前缀聚类卡片」与「全局 `Project × Skill` 二维矩阵」双视角可视化维护 `skillhub.yaml`。
    3. **编辑器规则头增强与版本提交（C 类增量）**：打开 `source/rule-index/*.md` 时顶部挂载 `applicable_path` 与 `description` 胶囊校验条；右侧提供「规则文档合成实时预览」抽屉；左侧提供轻量 Git 提交推送栏。
    4. **同步诊断与残留清理（D 类）**：Dry-Run 预览软链/副本操作与 `AGENTS.md` / `GEMINI.md` 文本 Diff，展示 Doctor 冲突报告并安全销毁未受管孤儿残留。

---

## 3. 页面矩阵与业务生命周期（从初始化到销毁）

画布严格遵循 **同一字母横向递增（同一页面的多个交互态）、不同字母按生命周期纵向排列** 规则：

| 分类 | 画布编号与名称 | 生命周期阶段 | 核心功能点与交互状态说明 |
| :--- | :--- | :--- | :--- |
| **A 类**<br>环境初始化 | `A01 - 环境与工作区页（展示本机路径映射与源端配置）` | 1. 创建与就绪 | 探测 `backend/.venv` Python 引擎；解析 `skillhub.yaml` 中的 `${*_PROJECT}` 变量并映射至本地 `.env`（未绑定项目自动安全跳过）；管理 `codex` / `claude` / `antigravity` 目录约定。 |
| **A 类**<br>交互补充 | `A02 - 环境与工作区页（路径气泡与新增源端弹窗交互）` | 1. 创建与就绪 | ① PC 端超长本地路径单行省略后的**鼠标悬停完整路径气泡**；② 点击「新增源端」弹出的自定义 Provider（如 `cursor`）注册模态框。 |
| **B 类**<br>配置装配 | `B01 - 项目装配页（单项目分组配置技能与规则）` | 2. 装配与配置 | 按单项目开关各源端及 `sync_mode`，按前缀（`docs-*`、`ui-*`、`docker-*`）自动聚类勾选 `Skills` / `Rules` / `Rule Index`，保注释保占位符回写 `skillhub.yaml`。 |
| **B 类**<br>交互补充 | `B02 - 项目装配页（全局矩阵勾选与状态悬停交互）` | 2. 装配与配置 | ① 切换至**全局二维矩阵视图**跨项目横向补齐漏配规范；② 单元格悬停弹出多源端状态差异气泡；③ 底部浮出未保存变更确认栏。 |
| **C 类**<br>编辑与协同 | `C01 - 源码编辑页（双模编辑与规则属性头校验）` | 3. 创作与提交 | 复用 Quillite 目录浏览与双模 Markdown 编辑器；顶部内嵌 YAML Front Matter 结构化胶囊表单与实时校验徽章；底部展示保存联动提示。 |
| **C 类**<br>交互补充 | `C02 - 源码编辑页（合成效果预览与内置版本提交）` | 3. 创作与提交 | ① 左侧展开 Git 版本管理栏（由 Go 宿主封装本地 `git` 命令驱动）一键提交推送；② 右侧展开目标项目 `GEMINI.md` / `AGENTS.md` 的**实时合成预览抽屉**。 |
| **D 类**<br>诊断与销毁 | `D01 - 同步诊断与清理页（变更差异预览与残留项检测）` | 4. 诊断与销毁 | 展示 4 项诊断指标卡、Dry-Run 链接/副本变更清单、主规则文档红绿文本 Diff、`provider-overlap` 警告，以及已从配置移除的**孤儿残留项勾选列表**。 |
| **D 类**<br>交互补充 | `D02 - 同步诊断与清理页（孤儿链接与副本安全销毁确认）` | 4. 诊断与销毁 | 点击高危按钮「清理选中」后的二次确认弹窗：展示 `LinkSafety` 非手写目录安全校验结果，明确区分 `unlink` 解除软链与 `rmtree` 移除旧副本。 |

---

## 4. 视觉设计系统与交互约束

### 4.1 色彩与字体变量（Design Tokens）
- **背景层级**：应用底色 `$bg-app (#F5F7FA)`、卡片/工作面 `$bg-surface (#FFFFFF)`、次级容器 `$bg-subtle (#F8FAFC)`、左侧活动栏 `$bg-activity (#181B20)`、代码与 Diff 区 `$bg-code (#0F172A)`。
- **语义主色**：主交互蓝 `$accent (#2563EB)`、正常绿 `$success (#16A34A)`、副本待刷新/警告橙 `$warning (#D97706)`、冲突/销毁红 `$danger (#DC2626)`。
- **字体排印**：标题 `$font-heading (Geist)`、正文控件 `$font-sans (Inter)`、路径/代码/YAML 键名 `$font-mono (Geist Mono)`。

### 4.2 组件强制规范
1. **按钮精简规范**：所有按钮文案统一采用 2~4 字直指功能的短语（如 `立即同步`、`预览变更`、`绑定目录`、`新增源端`、`保存配置`、`合成预览`、`提交推送`、`清理选中`、`确认清理`）；辅助说明统一放置在卡片副标题或状态提示栏中。
2. **文本溢出与气泡规范**：表格路径列、Git 变更文件路径及索引表窄列严禁溢出容器；PC 端单行省略处均须支持鼠标悬停深色气泡（Tooltip）展示完整路径（参考 `A02`、`B02`），交互逻辑记录于各组件 `context` 字段中。
3. **禁止外置差异说明块**：所有页面元数据、跳转链路、CLI 调用契约及状态差异均写入节点 `context` 属性，不在画布内额外绘制便签或差异说明色块。

---

## 5. `frontend` (Wails/Go) 与 `backend` (Python) 桥接契约

`frontend/` 下的 Wails Go 宿主通过子进程调用 `../backend/main.py` 同步核心（无需常驻后台 HTTP 服务），需在 `backend/main.py` 扩展以下 `--json` 接口支撑本设计稿全部功能点：

1. `python backend/main.py status --json`：返回各项目及源端的 `LinkState` 汇总、`.env` 未绑定变量列表及 `copy` 过期项（驱动顶栏与 `A01`、`B01`、`B02`）。
2. `python backend/main.py doctor --json`：返回 `DoctorIssue` 列表与未受管孤儿残留项扫描结果（驱动 `D01`）。
3. `python backend/main.py sync [--dry-run] --json`：执行同步或返回待执行链接/副本动作与主规则文档文本 Diff（驱动顶栏同步、`C02` 合成预览与 `D01`）。
4. `python backend/main.py clean --targets <paths...> --json`：经 `LinkSafety` 校验后安全移除选中的孤儿软链或旧副本（驱动 `D02`）。
5. **配置保注释回写**：使用 `ruamel.yaml` 修改根目录 `skillhub.yaml` 的 `providers` 与 `projects` 节点，确保不展开 `${*_PROJECT}` 环境变量且不丢失原有注释。
