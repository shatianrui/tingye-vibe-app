---
name: notes
description: 管理摘记：给某本书添加划线/书签（章节+引文+笔记）、按书筛选、导出 Markdown。用户提到「摘记」「划线」「书签」「笔记」「导出」时加载。
---

# 摘记 · Notes

数据文件 `~/.vibe/plugins/tingye-reader/data/notes.json`（模型见 knowledge `tingye-reader:reader-data-model`），通过 `tingye_store` 读写。

## 命令速查

```bash
python -m tingye_store add-note --book "书名" --chapter "第三章" --quote "引文" --note "我的笔记" --kind highlight
python -m tingye_store list-notes [--book "书名"]
python -m tingye_store export-notes [--book "书名"]   # Markdown 输出到 stdout
```

`--kind` 为 `highlight`（划线，UI 上陶土竖线）或 `bookmark`（书签，UI 上发丝线）。

## 行为约定

- 添加摘记前先用 `get-book`/`list-books` 确认书存在，不存在则提示先加入书库。
- 引文保持原文逐字引用，不要改写。
- 导出 Markdown 按书分组、组内按时间倒序，格式：`> 引文` / `> 笔记：…` / `—— 章节 · 日期`。
- 列表回复给用户时用暖纸排版：白卡 + 左侧陶土竖线（引用类），宋体引文 17 + ink3 出处行（书名 · 章节 · 等宽时间）。
