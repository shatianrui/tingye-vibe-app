# 听页·阅读知识库 · Tingye Reader — 设计总稿

> 参考 **tingye-ios（听页）** 的 v31「暖纸」设计系统（`Design/v31-anthropic/DESIGN.md` + `Design/design-spec.json` + `Tingye/Theme.swift`）设计的一款个人阅读知识库 app，以 **Mistral Vibe 插件**形式发布。设计语言 100% 沿用暖纸：纸、墨、线、陶土。

- 设计系统来源：https://github.com/shatianrui/tingye-ios（MIT）
- 机器可读令牌：`ai.mistral.vibe/knowledge/warmpaper-design-system/tokens.json`
- 组件规格：`ai.mistral.vibe/knowledge/warmpaper-design-system/components.md`
- 可视化原型：`app-preview/index.html`（浏览器直接打开，支持日/夜切换）

## 0. 一句话主张

把阅读管理当成一张安静的书桌：**纸、墨、线、陶土**走遍每一屏。层级靠留白与发丝线，不靠色块与阴影；陶土只出现在「正在发生」的地方（在读、进度、主动作）。

## 1. 信息架构（四屏，对应 tingye v29「书房」单一导航）

```
01 书房（首页）  Masthead + 续读大卡 + 今日一句引文 + 书架列表 + StatBlock 今日统计
02 书库         搜索 + 书籍/漫画 Chip + 列表/网格 + 详情（StatBlock 三联：进度/累计时长/摘记数）
03 阅读         沉浸式正文（8 色阅读纸）+ 顶栏无底 + 底栏白面板（ProgressLine + 目录/排版/摘记/更多）
04 摘记         筛选 Chip + 摘记卡（引用类陶土竖线 / 书签类发丝线）+ 空态 EmptyState
```

Vibe 插件内的对应实现：skill `tingye-reader:library`（书房+书库）、`tingye-reader:reading-session`（阅读+统计）、`tingye-reader:notes`（摘记）、`tingye-reader:warmpaper-design`（设计）、子代理 `tingye-reader:librarian`（司书）。

## 2. 色彩系统（节选，完整见 tokens.json）

| 令牌 | 日间 | 夜间 | 用途 |
|---|---|---|---|
| paper | #FAF9F5 | #141413 | 唯一页面底 |
| surface | #FFFFFF | #1E1C1A | 卡片/输入框 |
| ink | #191817 | #F5F3EC | 主墨，主按钮墨底纸字 |
| ink3 | #6B6960 | #9C988E | 说明文字 |
| line | #E6E3D9 | #2E2C29 | 发丝线 0.5–1pt |
| clay | #D97757 | #D97757 | 唯一品牌色，每屏 ≤2 处面 |
| clayDeep | #AC4A26 | #F0AD88 | 陶土字 ≥4.5:1 |
| claySoft | #F7EAE3 | #3E2A21 | 选中行/跟读带/签底 |

## 3. 字体 / 形状 / 间距 / 动效

- 字体：宋体 serif 标题（34/28/20/17–20，仅 Regular）；系统体 sans 16/15/13；kicker 12 semibold 字距+2；数字等宽 tabular-nums。
- 圆角：卡 14 / hero 16 / 按钮 10 / 小标签 8 / 胶囊全圆 / 封面 min(8, w·0.06)。
- 间距：4/8/12/16/24/32/48；页边距 24；卡内边距 20；行高 ≥52；按钮高 50。
- 深度：先发丝线后阴影（卡黑 6% r12 y2，深色减半；浮层黑 6% blur20 y8）。
- 动效：pressSpring(response 0.32, damping 0.86)；按压仅透明度 0.88；尊重 Reduce Motion。

## 4. 逐屏规格

### 01 书房
Masthead（kicker = 日期 + 「书房」，宋体 34）；续读大卡：白卡 + 左封面（CoverView） + 右宋体书名 + 章节行 + ProgressLine + ClayButton「继续阅读」+ SecondaryButton「开始专注」；「今日一句」为编辑引文（3pt 陶土竖线 + 宋体 20 + ink3 出处）；书架 HairlineRow 列表（宋体书名 + ink3 元数据 + 等宽进度%），在读书 SealDot；底部 StatBlock 三联（今日分钟/连续天数/藏书数）。

### 02 书库
搜索框（radiusField 10 + lineField 描边）+ Chip 行（全部/书籍/漫画/在读）；列表或网格切换（SegmentedBar）；行：封面 + 书名 + 作者 · 进度% · 最近日期；详情页 StatBlock 三联（进度/累计时长/摘记数）+ PrimaryButton「打开」+ 目录预览 HairlineRow（当前章 clayDeep 字）。

### 03 阅读
正文 8 色阅读纸（tokens.readerPapers，默认宣纸 = paper）；顶栏无底（返回 + 宋体章名 17 两行钳制 + 右图标组）；底栏整面白面板：ProgressLine 加粗 + 两端等宽页码/时间 + 章节前后 + 目录/排版/摘记/更多；跟读高亮 = clay 铺满淡底带（浅纸 14% / 深纸 26%），禁用竖线替代。

### 04 摘记
Masthead + 筛选 Chip（全部/划线/书签/按书）；摘记卡 PaperCard：引用类左 3pt 陶土竖线、书签类发丝线；宋体引文 17 + ink3 出处（书名 · 章节 · 等宽时间）；空态 EmptyState（宋体 22 + 说明 14 ink3 + 单个 PrimaryButton）。

## 5. 硬纪律（交付前自检）

1. 页面底永远是 paper；2. 陶土面每屏 ≤2；3. 无渐变色块；4. 圆角/间距/阴影只走令牌；5. 标题宋体、数字等宽、中文禁斜体/合成粗体；6. 状态双通道；7. 图标按钮 ≥44pt；8. 日/夜两套齐全；9. 一眼能认出是暖纸设计。

## 6. 数据与统计口径（沿用 tingye）

- 本地 JSON 存储（library/notes/sessions），见 knowledge `reader-data-model`。
- 位置协议「章 + 句子序号」；**读听位置分离**。
- 统计只计纯阅读会话；连续天数从今天/昨天向前连续有会话的天数。

## 7. 无障碍

动态字号下 Masthead 标题可缩至 24 不裁切；所有图标按钮 ≥44pt；clayDeep 对纸面对比度 ≥4.5:1（自动化断言）；支持 Reduce Motion；焦点环 = 陶土双通道。

## 8. 发布

- 格式：Agent Plugins 1.0（`plugin.json` + `skills/` + `ai.mistral.vibe/`）。
- 安装：`~/.vibe/plugins/tingye-reader/`（用户全局，Vibe 自动加载）。
- 用法：`/tingye-reader:library`、`/tingye-reader:notes`、`/tingye-reader:reading-session`、`/tingye-reader:warmpaper-design`，或唤起子代理 `tingye-reader:librarian`。
- 预览：浏览器打开 `app-preview/index.html`。
