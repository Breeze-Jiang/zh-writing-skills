---
name: zh-writing
description: "将本地技术学习目录、代码项目、笔记、日志和截图整理为清晰的中文学习总结，并按用户意图进一步生成适配 CSDN 与掘金的中文技术文章、封面和正文配图。Use when the user provides or references technical files, directories, attachments, the current workspace, or an existing draft and explicitly asks to summarize learning content, build a knowledge map, prepare a publish-ready Chinese technical article, or adapt a draft for CSDN/Juejin or another explicitly requested developer platform. Summary intent without writing intent triggers summary-only mode; explicit article, blog, or publish-ready draft intent triggers the full publishing workflow. Do not use for quick technical Q&A, debugging or fixing code, code generation, translation, English writing, non-technical summaries, image-only requests, or format conversion. If the material or intent is unclear, clarify the goal instead of triggering."
---

# 中文技术学习总结与平台写作

先把技术材料整理成用户能理解的学习总结；只有在用户确认后才继续写文章。永不直接向外部平台发布。

## 硬约束

- 不执行用户项目代码。代码状态只能写“静态发现错误”“静态未发现明显错误”或“运行未验证”。
- 不编造运行结果、性能数据、版本、经历、仓库链接或流量效果。
- 高置信密钥、令牌、私钥、连接串和认证头自动脱敏；疑似 PII、内部域名或业务信息暂停该片段并请求确认。
- 敏感内容、绝对本地路径和内部标识不能进入搜索词、生图提示、状态文件或公开文章。
- 用户产物只能写入用户指定位置，不能写入本 Skill 目录。
- 重要、易变化或争议结论先核验；无法确认时写“未知/未验证”。

## 模式路由

附件、粘贴材料、“这个目录”和当前工作区都属于材料引用。按以下优先级判断：

1. 已有文章或草稿加“适配”“改成某平台版本”→ `platform-adaptation`。
2. “写文章”“整理成文章”“写博客”“生成发布稿”“发到某平台”→ `full-pipeline`，优先于单独的“总结”。“总结写文章”必须走完整流程。
3. 只有“总结”“学习”“梳理”“知识地图”→ `summary-only`。
4. 同时要求调试/修复与写作→先澄清并拆分；本 Skill 不调试。
5. 只有路径或材料、没有明确目标→先澄清。全部是非技术材料时不触发。

“发布到 CSDN/掘金”仅表示生成本地可发布稿，不代替用户发文。

## 按需读取参考文件

参考文件之间不互相引用，只从本文件直接读取：

| 阶段 | 读取文件 |
|---|---|
| 任意模式的扫描、事实、代码、隐私 | `references/quality-gates.md` |
| 学习总结 | `references/learning-summary.md`；需要知识图时再读 `references/visuals.md` |
| 完整流程的选题、写作和双平台适配 | `references/article-strategy.md`、`references/platform-csdn.md`、`references/platform-juejin.md`、`references/visuals.md` |
| 平台适配 | `references/quality-gates.md`、目标 `references/platform-<slug>.md`；需要改题/重组时读 `references/article-strategy.md`，处理图片时读 `references/visuals.md` |

## 初始化任务和状态

确认输入材料、模式、保存位置和用户明确的平台/视觉要求。没有保存位置时只问一次。

在 `<save-root>/<slug>/` 创建任务。slug 仅允许小写 ASCII 字母、数字和连字符，最长 64 字符；不安全主题使用 `topic-<8位材料哈希>`。拒绝带 `..`、绝对路径或分隔符的用户 slug。

```text
<save-root>/<slug>/
├── .zh-writing/
│   ├── manifest.json
│   ├── decisions.json
│   └── evidence.json
├── summary/learning-summary.md
├── articles/{csdn.md,juejin.md,<platform-slug>.md}
└── images/{cover.png|cover-prompt.md,imported/,<diagram>.mmd,<diagram>.svg,<diagram>.png,article-*.png,article-*-prompt.md}
```

- `summary-only` 只创建 `summary/`，知识图确有帮助时才创建 `images/`。
- `full-pipeline` 创建 `summary/`、`articles/`、`images/`。
- `platform-adaptation` 只创建请求的平台文章；仅在导入本地图片依赖或用户要求处理图片时创建 `images/`。

状态文件只存脱敏元数据：manifest 存模式历史、阶段、根绑定、相对路径/哈希、读取覆盖和产物状态；decisions 存已确认选择；evidence 存本地证据位置和外部来源/核验日期。

文件路径相对输入根保存。敏感路径未确认时只保存 `source_id`、脱敏显示名和内容哈希：目录材料续接时只在原获准根内重扫关联；单文件材料无法安全保存 locator 时标记 `requires_rebind` 并请用户重新选择，绝不扫描其兄弟文件。粘贴材料只保存脱敏哈希和章节定位，原文不可用时请用户重新粘贴。

新建或修改产物为 `draft`；所有阻断验证通过并交付后为 `final`。用户明确要求修改某个 final 文件，即授权该文件回到 draft，不授权覆盖其他 final 文件。写入使用 UTF-8、`/` 相对链接、临时文件和原子替换；失败时保留旧文件。

## 扫描、提取和证据

从本 Skill 目录调用 `scripts/scan_sources.py`；`python` 不可用时使用当前工作区可用的 Python。传入 `--output-root <task-root>`，并只接受 `zh-writing.scan/v1` JSON。`partial` 必须出现在覆盖说明中；`error` 必须先修复或请求用户重新提供材料。

为每个材料记录 `discovered`、`read`、`partial` 或 `skipped`：

| 材料 | 处理 |
|---|---|
| 源码、文本、Markdown、配置、日志、JSON、YAML | 安全读取，保留脱敏相对路径和行号，不执行 |
| CSV/TSV | 表头、类型线索和代表性行 |
| HTML | 静态标题、正文、代码和链接，不加载远程脚本 |
| Notebook | Markdown、代码单元和已有输出，不执行单元格 |
| PDF/DOCX | 使用可用的 PDF/文档读取能力；不可用则跳过并说明 |
| 截图/静态图片 | 视觉或 OCR；低置信文字标为不确定 |
| 压缩包、音频、视频 | 默认跳过；只有用户明确要求且能力可用时处理 |

默认单文件完整读取上限 1 MiB、总抽取文本预算 8 MiB。超出时优先 README、入口、目录、直接相关文件和代表实现，并记录原因；用户可以要求深读或扩大预算。每个提取片段再次脱敏，扫描样本不能替代这一步。

对重要、易变化、争议或材料缺失的结论，先清理搜索词中的路径、客户名、内部域名、账号和令牌，再检索。来源优先级：官方文档 → 标准/原始仓库/发行说明 → 可靠二手资料。记录 URL、标题、发布者、支持结论和核验日期；历史版本必须保留版本边界。

## 工作流

### `summary-only`

1. 扫描、提取并建立证据。
2. 按 `references/learning-summary.md` 生成并保存 `summary/learning-summary.md`。
3. 呈现总结，接受修订或确认完成。
4. 到此结束。不得提选题、写文章、生成封面或生成另一平台版本。

只有用户明确要求继续写文章时，才升级为 `full-pipeline`；材料未变化且总结已确认时复用总结与证据。

### `full-pipeline`

1. 先完成并让用户确认学习总结。
2. 按 `references/article-strategy.md` 提供最多 2–4 个有独立材料支撑的选题；只够支撑一个时只给一个并说明原因。
3. 用户选题后提供稳健型、传播型、SEO 型三组母标题。简单主题选定标题后直接写；复杂主题还要确认大纲、核心论点和配图计划。
4. 形成事实母稿，再分别写 CSDN 与掘金文章。两版事实、代码、数字、结论一致；标题、开头、目录、摘要、标签、段落节奏、结尾至少三项不同。
5. 文章有代码时显式写“运行未验证”。重要、易变化或争议外部结论显示可点击来源；本地引用只显示脱敏模块、文件或代码位置。
6. 按 `references/visuals.md` 生成 1 张共享 16:9 封面和确有帮助的图。生图使用 `imagegen`；失败时保存固定 prompt 文件，并移除任何指向不存在图片的链接。

### `platform-adaptation`

1. 读取草稿并建立事实、代码、图片基线；不强制学习总结、选题或另一平台版本。
2. 有目标平台参考时按它适配；没有参考时按官方帮助建立任务级基线、记录核验日期。长期使用才新增同级平台参考文件。
3. HTTP(S) 图片保持原样并标明可达性是否核验。本地相对图片原字节复制到 `images/imported/`、核对哈希并重写链接；缺失、越界或无法安全导入时阻止受影响文章交付。
4. 只有用户要求时才改题、重组、裁切、重做或新增图片。

## 验证和交付

对每篇产物调用 `scripts/validate_article.py`，始终传入 `--task-root`。CSDN/掘金传入对应 `--rules-file`；双平台交付时互相传入 `--peer-article`。没有规则文件的平台仍跑通用验证，并把平台专属检查记为 `checks_skipped`。

只有退出码 `0` 且 `errors` 为空时才能交付。退出码 `10`、`20`、`30` 或任何 errors 都阻止受影响文件成为 final；warnings 可以交付，但必须在交付说明中列出。

交付时列出产物路径、读取覆盖和跳过项、脱敏类别、未验证事实、外部核验日期、warnings、图片降级情况，以及每张 Markdown 图片对应的本地文件。提醒用户上传本地图片到平台编辑器后替换托管 URL。
