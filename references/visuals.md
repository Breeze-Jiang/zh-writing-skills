# 视觉资产

## 资产选择

完整流程固定生成两张由两版文章共享的 16:9 可选封面：`cover-handdrawn`（温暖手绘笔记风）和 `cover-isometric-3d`（柔和等距 3D 风）。只有平台确有不同裁切要求时才派生裁切版本。架构、流程、数据流等技术关系优先使用 Mermaid 或其他确定性图表。解释性插图只在图示能明显提升理解时使用。

当至少有三个相互关联的概念、组件、分支或连续步骤，且短段落难以清楚表达关系时，再增加知识图或正文图。单一事实、一步操作和简单清单不配图。

## 生成与尺寸

生成实际位图时显式使用 `imagegen`，为两种风格各调用一次。封面首选 `1600×900`，不得低于 `1200×675`。主体与关键文字放在画面中央 80% 安全区；在 375 px 宽移动端预览中仍需可辨认。不要让生成模型猜测精确技术关系、绘制标题文字、品牌标识、水印或大量中文小字。

每张图片必须有稳定文件名、相对链接和有意义的替代文本；文件须能被基础图片校验读取，图后附图注或关键结论。确定性技术图表保留源文件，并尽可能同时输出 SVG 或 PNG；源文件和渲染结果必须表达相同关系。

## 降级与链接

生成不可用或失败时，分别保存 `images/cover-handdrawn-prompt.md` 与 `images/cover-isometric-3d-prompt.md`；正文插图仍保存为 `images/<name>-prompt.md`。每份提示词文件记录与文章方案一致的英文提示词、尺寸和失败原因。提示词文件是降级产物，绝不作为缺失图片链接到 Markdown 中；用文字解释或确定性图表补足对应位置。

## 双风格封面提示词

先从文章提取可被材料支持的技术对象、它们的关系、读者收益和一个可视化动作。只把已确认的关系画进图中；没有足够材料时用抽象数据流、模块卡片或符号替代，不虚构产品界面、指标或品牌。

### `cover-handdrawn`

使用以下英文提示词骨架，并用文章事实替换尖括号内容：

```text
Use case: illustration-story
Asset type: 16:9 technical article cover, 1600x900
Primary request: a warm hand-drawn visual explanation of <technical topic>. Show <confirmed object A> and <confirmed object B> connected by <confirmed relationship or flow>, communicating <reader benefit>.
Style/medium: colored-pencil shading, fine black liner pen, lightly imperfect notebook doodle, subtle watercolor washes on warm cream textured paper.
Composition/framing: wide landscape composition; keep the main objects in the central 80% safe area; use arrows, small abstract symbols and restrained margin annotations only when supported by the article.
Lighting/mood: warm, human, curious, approachable, easy to understand.
Color palette: cream paper, charcoal linework, soft lavender, sky blue and coral accents.
Constraints: make the technical relationship legible; no title text, no readable words, no Chinese characters, no logos, no brand marks, no watermark, no invented metrics or UI details.
```

保存成功图像为 `images/cover-handdrawn.png`；不可用时把完整填充后的提示词和失败原因保存为 `images/cover-handdrawn-prompt.md`。

### `cover-isometric-3d`

使用以下英文提示词骨架，并用同一组文章事实替换尖括号内容：

```text
Use case: stylized-concept
Asset type: 16:9 technical article cover, 1600x900
Primary request: a charming isometric soft-3D illustration of <technical topic>. Place <confirmed object A> and <confirmed object B> in a clear isometric scene, connected by <confirmed relationship or flow>, communicating <reader benefit>.
Style/medium: clean low-poly soft 3D product illustration, rounded forms, translucent connection path, soft materials and long gentle shadows.
Composition/framing: wide landscape isometric view; keep all essential objects in the central 80% safe area; make the confirmed flow readable from left to right or top to bottom.
Lighting/mood: warm dual-direction studio light, playful, calm, educational.
Color palette: warm cream background, soft purple, mint green and golden-yellow accents.
Constraints: no title text, no readable words, no Chinese characters, no logos, no brand marks, no watermark, no invented metrics, code, dashboards or unsupported product details.
```

保存成功图像为 `images/cover-isometric-3d.png`；不可用时把完整填充后的提示词和失败原因保存为 `images/cover-isometric-3d-prompt.md`。

只有图片已经存在并通过基础验证后，才能写入 Markdown 图片链接。最终交付列出每个 Markdown 中图片位置与对应本地资产，提醒用户上传到平台后替换为托管 URL。

## 平台适配稿图片

适配已有文章时，先清点原图。公开 HTTP(S) 链接可保留，并标注可达性是否已验证；本地相对图片按原字节复制到 `images/imported/`、核对哈希后重写链接。图片缺失、路径越界或无法安全复制时暂停受影响文章，等待用户选择移除、补充或替代方案。除非用户明确要求，不裁切、重做或新增图片。
