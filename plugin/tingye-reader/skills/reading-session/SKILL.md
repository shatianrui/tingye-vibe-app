---
name: reading-session
description: 开始/结束阅读会话、查看阅读统计（今日/本周/累计/连续天数）。用户提到「开始阅读」「读了多久」「统计」「连续天数」「专注」时加载。
---

# 阅读会话 · Reading Session

数据文件 `~/.vibe/plugins/tingye-reader/data/sessions.json`，通过 `tingye_store` 读写。

## 命令速查

```bash
python -m tingye_store session-start --book "书名"   # 开始计时（同书同时只能有一个进行中会话）
python -m tingye_store session-end --book "书名"     # 结束并写入分钟数（最少 1 分钟）
python -m tingye_store stats                          # 今日/本周/累计分钟、连续天数、藏书数、摘记数
```

## 统计口径（沿用 tingye）

- 只有**阅读会话**计入统计，是纯阅读数字，不混入仅听音频的时间。
- 连续天数：今天没读则从昨天往前算；每天只要有 ≥1 个已结束会话即算一天。
- 结束会话时同步把该书进度 `updatedAt` 刷新（保持「最近在读」排序正确）。

## 输出排版（暖纸 StatBlock）

回复时用 StatBlock 三联排版：宋体大数字（30pt）+ kicker 式标签（ink3），例如：

```
今日 25 分钟   本周 3 小时   连续 6 天
藏书 12 本 · 摘记 38 条 · 累计 41 小时
```
