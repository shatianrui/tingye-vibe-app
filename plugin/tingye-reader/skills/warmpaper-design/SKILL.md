---
name: warmpaper-design
description: 当用户要设计/改造界面、生成页面原型、讨论视觉风格，或提到「暖纸」「tingye」「听页风格」时加载。按 tingye-ios 暖纸设计系统输出设计稿、tokens 或 HTML 原型。
---

# 暖纸设计 · Warm Paper Design

本 skill 把 tingye-ios（听页）的「暖纸」设计系统落到任何界面设计任务上。完整规范在 knowledge `tingye-reader:warmpaper-design-system`（tokens.json + components.md + KNOWLEDGE.md），设计时先读它。

## 做事规则

1. **先读令牌，再动手**：所有颜色/圆角/间距/阴影/动效必须来自 `tokens.json`，页面禁止写死数值、禁止渐变色块、禁止蓝调灰。
2. **一句话主张**：界面是一张安静的书桌——纸（paper #FAF9F5）、墨（ink #191817）、线（line #E6E3D9）、陶土（clay #D97757）。层级靠留白与发丝线，不靠色块与阴影。
3. **陶土纪律**：陶土是唯一彩色，每屏至多 2 处面；陶土按钮每屏至多 1 个且必须是主动作；焦点环 = 陶土（不用蓝），状态双通道（颜色+文字）。
4. **字体**：标题宋体 serif（34/28/20/17–20，仅 Regular），控件系统体 sans（16/15/13），kicker 12 semibold 字距 +2，数字一律等宽 tabular-nums。中文禁斜体、禁合成粗体。
5. **组件复用**：优先用 components.md 里的 18 个组件（PaperCard / HairlineRow / Masthead / ProgressLine / ClayButton …），不要自造新组件。
6. **深色模式**：所有颜色都有 light/dark 成对值，设计稿必须同时给出两套。
7. **动效**：只允许 pressSpring（response 0.32, damping 0.86）和按压透明度 0.88；尊重 Reduce Motion。

## 交付形式（按用户要求选）

- **设计稿文档**：输出 DESIGN.md 风格文档（主张 → tokens 表 → 组件 → 逐屏规格 → 陶土点名自检 → 无障碍）。
- **HTML 原型**：生成单文件 HTML，CSS 变量直接映射 tokens.json（`--paper`/`--ink`/`--clay`…），宋体用 `"Noto Serif SC","Songti SC",serif` 回退栈，支持日/夜切换。可参考插件内 `app-preview/index.html` 的结构。
- **改现有代码**：指出违规点（写死数值、蓝焦点、渐变、陶土超限）并给出改法。

## 自检清单（交付前必过）

1. 页面底是 paper 而非纯白/冷灰；2. 陶土面 ≤2/屏；3. 无渐变；4. 圆角间距全部来自令牌；5. 标题宋体、数字等宽；6. 状态双通道；7. 图标按钮 ≥44pt；8. 日/夜两套齐全。
