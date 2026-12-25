---
name: reader-data-model
description: 听页·阅读知识库的本地数据模型：library.json / notes.json / sessions.json 的 schema、位置协议（章+句）、读听分离与统计口径。读写书库数据前加载。
display_name: 阅读数据模型
icon: database
---

# 阅读数据模型（本地 JSON 存储）

灵感来自 tingye-ios 的本地书库协议（`Documents/TingyeNative/<owner>/Books`、位置协议「章 + 句子序号」、读听位置分离、BackupPacket v2）。

数据目录：`~/.vibe/plugins/tingye-reader/data/`（由 `tingye_store` 库自动创建）

## library.json

```json
{
  "owner": "guest",
  "books": [
    {
      "id": "b_01J…",
      "title": "书名",
      "author": "作者",
      "source": "导入来源（本地文件 / URL / 手动添加）",
      "format": "txt | epub | pdf | markdown | …",
      "type": "book | comic",
      "addedAt": "2026-01-01T08:00:00Z",
      "progress": { "percent": 42, "chapter": "第三章", "page": 128, "updatedAt": "…" },
      "readingPosition": { "chapter": "第三章", "sentence": 12 },
      "listeningPosition": { "chapter": "第二章", "sentence": 3 },
      "hidden": false
    }
  ]
}
```

约定：
- **读听分离**：`readingPosition` 与 `listeningPosition` 独立保存，协议为「章 + 句子序号」，不改成字符偏移。
- 列表默认按最近阅读排序，只使用阅读记录；进度 percent 为 0–100 整数。

## notes.json

```json
{
  "notes": [
    {
      "id": "n_01J…",
      "bookId": "b_01J…",
      "chapter": "第三章",
      "quote": "划线引文",
      "note": "我的笔记（可为空）",
      "kind": "highlight | bookmark",
      "createdAt": "2026-01-01T08:00:00Z"
    }
  ]
}
```

- 引用类摘记在 UI 上左侧陶土竖线，书签类为发丝线（暖纸组件语言）。
- 导出为 Markdown 时按书分组、按时间倒序。

## sessions.json

```json
{
  "sessions": [
    { "id": "s_01J…", "bookId": "b_01J…", "start": "ISO8601", "end": "ISO8601", "minutes": 25 }
  ]
}
```

- **统计口径沿用 tingye**：只有阅读会话计入统计（纯阅读数字），不混入仅听音频的时间；首页「今日阅读 / 连续天数」只取阅读会话。
- 连续天数 = 从今天（或昨天，若今天还没读）向前连续有会话的天数。

## 操作入口

所有读写走插件自带的 Python 库（已挂到 PYTHONPATH）：

```bash
python -m tingye_store init
python -m tingye_store add-book --title "…" --author "…" --source "…" --format txt --type book
python -m tingye_store list-books [--query …]
python -m tingye_store progress "书名" --percent 42 --chapter "第三章" --page 128
python -m tingye_store remove-book "书名"
python -m tingye_store add-note --book "书名" --chapter "第三章" --quote "…" --note "…" [--kind highlight]
python -m tingye_store list-notes [--book "书名"]
python -m tingye_store export-notes [--book "书名"]   # 输出 Markdown 到 stdout
python -m tingye_store session-start --book "书名"
python -m tingye_store session-end --book "书名"
python -m tingye_store stats                          # 今日 / 本周 / 累计 / 连续天数
```

所有命令输出 JSON 到 stdout（人类可读的暖纸风格排版由 skill 负责）。
