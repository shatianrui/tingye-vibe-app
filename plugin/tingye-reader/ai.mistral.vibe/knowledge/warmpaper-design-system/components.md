# 暖纸组件规格（Warm Paper Components）

来源：tingye-ios v31「暖纸」§5 组件语言。所有组件只吃令牌（tokens.json），页面禁止写死圆角/间距/阴影数字。

| 组件 | 规格 |
|---|---|
| `PaperBackground` | paper 底 + 可选顶部眉题区，全屏统一入口 |
| `Masthead` | 眉题行（kicker + 右侧动作）+ 宋体大标题 + 可选副行 |
| `SectionHeader` | 宋体 20 + 右侧文字按钮（陶土字 clayDeep） |
| `PaperCard` | surface 白卡 + line 发丝线 + 极淡柔影，内边距 20，圆角 14 |
| `HairlineRow` | 行间 0.5pt 发丝线，无卡壳；左图右文或左文右值，最小高 52 |
| `PrimaryButton` | 墨底（ink）纸字（paper），圆角 10，高 50，15pt；夜间反转 |
| `ClayButton` | 陶土底（clay）+ onClay 字，圆角 10，高 50；**每屏至多一个**，必须是该屏主动作（继续阅读/开始播放） |
| `SecondaryButton` | surface 白卡 + 发丝线 + 墨字 |
| `TextButton` | clayDeep 陶土字，无下划线 |
| `Chip` | 胶囊：选中墨底纸字，未选白卡 + 发丝线 |
| `SegmentedBar` | 轨道 surface2，滑块 surface + 发丝线，文字 13 |
| `ProgressLine` | 高 3，轨道 line，已读段 clay，圆头 |
| `SealBadge` | claySoft 淡底 + clayDeep 字 11pt，圆角 8；状态必须带文字（双通道） |
| `SealDot` | 6pt clay 圆点 + 文字（如「在读」），不用纯色点单独表意 |
| `CoverView` | coverRadius = min(8, w*0.06) + 发丝线描边 + 内侧 1pt 高光线 |
| `SheetChrome` | 面板顶圆角 14、抓手条 line 色、宋体标题 20、右上关闭为无底图标按钮 |
| `EmptyState` | 宋体标题 22 + 系统体说明 14（ink3）+ 单个 PrimaryButton |
| `StatBlock` | 宋体大数字 30 + kicker 式标签（ink3） |
| `CircleIconButton` | 44pt 命中区，无底无描边，图标 ink2 |

图标：SF Symbols 风格，线宽 regular，经统一映射层调用（界面不直接写散落的符号名）。
