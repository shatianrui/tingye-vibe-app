---
name: library
description: 管理听页书库：添加书籍、搜索、更新阅读进度（百分比/章节/页码）、读听分离位置、删除。用户提到「书库」「添加书」「进度」「在读」时加载。
---

# 书库 · Library

通过插件自带的 Python 库 `tingye_store`（已挂 PYTHONPATH）读写 `~/.vibe/plugins/tingye-reader/data/library.json`。数据模型见 knowledge `tingye-reader:reader-data-model`。

## 命令速查（bash 中执行，输出 JSON）

```bash
python -m tingye_store init
python -m tingye_store add-book --title "书名" --author "作者" --source "来源" --format txt --type book
python -m tingye_store import-book /path/to/书.epub --author "作者"   # v1.1：导入 TXT/MD/EPUB，服务端同款解析，得章节正文
python -m tingye_store list-books [--query 关键词]
python -m tingye_store get-book "书名或ID"
python -m tingye_store chapter "书名" 0          # v1.1：第 0 章正文（按句切分，章+句位置协议）
python -m tingye_store search "书名" 关键词       # v1.1：书内搜索，上限 200 命中（tingye 口径）
python -m tingye_store progress "书名" --percent 42 --chapter "第三章" --page 128
python -m tingye_store position "书名" --mode read --chapter "第三章" --sentence 12   # mode: read=阅读位置 / listen=听书位置，二者独立
python -m tingye_store hide "书名" --hidden 1     # v1.1：隐藏书籍（列表默认不显示）
python -m tingye_store backup-export             # v1.1：导出整库快照 JSON（format=tingye-backup-v1）
python -m tingye_store backup-import 快照.json    # v1.1：恢复，校验格式，只替换同名书籍
python -m tingye_store set-goal 45               # v1.1：每日阅读目标（分钟）
python -m tingye_store remove-book "书名"    # 删除会一并清理该书摘记，先向用户确认
```

## 行为约定（沿用 tingye）

- 点书默认「翻开正文」：更新进度时同步写 `readingPosition` 章节。
- 列表默认按最近阅读排序，只使用阅读记录；听书位置独立保存。
- 删除是破坏性操作，必须先向用户确认。
- 搜索支持书名与作者模糊匹配。

## 输出排版（暖纸风格）

给用户的列表一律用暖纸语言排版：宋体书名 + ink3 元数据行（作者 · 进度% 等宽数字 · 最近阅读日期），在读书籍前置陶土点 +「在读」文字（SealDot，双通道）；进度用 ProgressLine 描述（轨道 line 色，已读段陶土）。示例：

```
● 在读  《书名》  作者 · 42% · 第三章 · 2026-01-02
─────── ProgressLine：━━━━━────────── 42%
```
