---
name: warmpaper-design-system
description: tingye-ios「暖纸」设计系统完整规范：色彩/字体/形状/间距/动效令牌、组件语言、逐屏规格、陶土纪律与无障碍规则。设计任何界面时加载。
display_name: 暖纸设计系统 · Warm Paper
icon: book
---

# 暖纸设计系统（Warm Paper）

来源：开源项目 **tingye-ios（听页）** 的 v31「暖纸」全界面设计 + v29「书房」design-spec.json + `Tingye/Theme.swift`。
仓库：https://github.com/shatianrui/tingye-ios （设计文档 `Design/v31-anthropic/DESIGN.md`、`Design/design-spec.json`）

## 0. 一句话主张

把整个 App 当成一张安静的书桌：**纸、墨、线、陶土**四种元素走遍每一屏。层级靠留白与发丝线，不靠色块与阴影；标题用宋体立住编辑感，控件用系统体保持顺手；**陶土是唯一的彩色，只出现在「正在发生」的地方**。

## 1. 色彩（完整令牌表）

机器可读版本见同目录 `tokens.json`。全梯度只许暖中性，禁止带蓝调的灰；白只出现在卡面与输入框，页面底永远是纸面。

| 令牌 | 日间 | 夜间 | 用途 |
|---|---|---|---|
| paper | #FAF9F5 | #141413 | 唯一页面底 |
| surface | #FFFFFF | #1E1C1A | 卡片、输入框、浮层 |
| surface2 | #F1EFE7 | #292724 | 分段轨道、听条底 |
| surfaceSunken | #F6F4EC | #191715 | 隔行、占位、代码块底 |
| ink | #191817 | #F5F3EC | 主墨；主按钮墨底纸字 |
| ink2 | #4A4741 | #C9C5BA | 正文副色 |
| ink3 | #6B6960 | #9C988E | 说明文字 |
| ink4 | #A3A099 | #6E6B64 | 时间戳、页脚 |
| line | #E6E3D9 | #2E2C29 | 发丝线 0.5–1pt |
| lineField | rgba(25,24,23,.14) | rgba(245,243,236,.16) | 输入框描边 |
| clay | #D97757 | #D97757 | 唯一品牌色，每屏 ≤2 处面 |
| clayDeep | #AC4A26 | #F0AD88 | 陶土字（对比度 ≥4.5:1） |
| claySoft | #F7EAE3 | #3E2A21 | 选中行、跟读带、状态签底 |
| onClay | #16130F | #16130F | 压在陶土面上的字 |
| danger | #B23A3A | #FF9FAD | 删除、错误 |
| dangerSoft | #F9ECEC | #382122 | 危险提示底 |
| focus | clay | clay | 焦点环（不用蓝），双通道 |

主按钮：日间墨底（ink）纸字（paper）；夜间反转。陶土按钮每屏至多 1 个，且必须是该屏主动作。

## 2. 字体

- 标题：宋体 serif，仅 Regular —— display 34 / 页标题 28 / 区块 20 / 卡片与书名 17–20 / 统计大数字 30 起。
- 正文与控件：系统体 sans —— 16 正文 / 15 控件 / 13 说明。
- 眉题 kicker：sans semibold 12，字距 +2.0，陶土字或 ink3。
- 数字：一律等宽（`tabular-nums` / `monospacedDigit`）。
- 禁止：粗体堆层级、斜体中文、合成字重。

## 3. 形状 / 间距 / 深度

- 圆角：卡片 14，hero 大卡 16，面板 sheet 14，按钮 10，输入框 10，小标签 8，胶囊全圆；书封 `min(8, w*0.06)`。
- 间距刻度：4 / 8 / 12 / 16 / 24 / 32 / 48；页边距 24（紧凑 20）；卡内边距 20；行最小高 52；区块间距 32；按钮高 50；图标按钮命中区 44。
- 深度：先发丝线，后阴影。卡片黑 6% radius 12 y 2（深色减半）；浮层黑 6% blur 20 y 8；夜间不用阴影，靠描边提亮一档。

## 4. 动效

只两条：`pressSpring`（spring response 0.32, damping 0.86）与按压 0.2s ease-out（仅透明度 0.88，不缩放/不下陷/不回弹）。尊重 Reduce Motion。

## 5. 组件语言（详见 components.md）

PaperBackground / Masthead / SectionHeader / PaperCard / HairlineRow / PrimaryButton（墨底） / ClayButton（每屏一个） / SecondaryButton / TextButton / Chip / SegmentedBar / ProgressLine / SealBadge / SealDot / CoverView / SheetChrome / EmptyState / StatBlock / CircleIconButton。

## 6. 逐屏规格（听页 app 四屏）

1. **书房（首页）**：Masthead（kicker = 日期 + 书房，宋体 34 大标题）；续读大卡（白卡、左封面、右宋体书名 + 章节行 + ProgressLine + ClayButton「继续阅读」+ 次按钮）；「今日一句」为编辑引文（3pt 陶土竖线 + 宋体 20 引文 + ink3 出处）；书架为发丝线分隔列表，宋体书名 + ink3 元数据（作者 · 进度% 等宽），在读带 SealDot。
2. **书库**：搜索 + 类型切换（书籍/漫画 Chip）；列表/网格二选一；行含封面、书名、进度百分比与最近阅读日期；详情页 StatBlock 三联（进度/累计时长/摘记数）+ PrimaryButton「打开」。
3. **阅读器**：顶栏无底（左返回 + 中宋体章名 + 右图标组）；底栏整面白面板（ProgressLine 加粗 + 两端等宽页码/时间 + 目录/排版/摘记/更多）；跟读高亮 = 陶土铺满淡底带（浅纸 14% / 深纸 26%），禁止用竖线替代。
4. **摘记**：Masthead + 筛选 Chip 行；摘记卡 = 白卡 + 左侧陶土竖线（引用类）/发丝线（书签类）；宋体引文 17 + ink3 出处（书名 · 章节 · 时间等宽）；空态走 EmptyState。

## 7. 阅读纸（8 种）

宣纸（默认，= 界面 paper）、纯白、旧书、雾灰、深蓝、浅灰、夜读、陶土纸 —— 日/夜成对色值见 `tokens.json → readerPapers`。「浅纸常亮」开关锁定日间值；海墨/烛夜类始终深色。

## 8. 硬纪律（自检清单）

1. 页面底永远是 paper，不出现纯白整页底与冷灰。
2. 陶土每屏 ≤2 处面；陶土字与淡底不计面，但不得借此铺色。
3. 圆角/间距/阴影只走令牌，页面不写死数值。
4. 标题宋体、控件系统体、数字等宽；中文不用斜体与合成粗体。
5. 状态一律双通道（颜色 + 文字/形状）。
6. 不出现渐变色块（封面图除外）。
7. 每个界面都要有辨识度：一眼能看出是暖纸设计。

## 9. 无障碍

关键标题/按钮/页签跟随动态字号；Masthead 标题可缩至 24 不裁切；图标操作 ≥44pt；对比度断言（clayDeep 对纸面 ≥4.5:1）；支持 Reduce Motion。
