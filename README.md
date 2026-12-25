# 听页·Vibe App · Tingye Vibe App

参考开源项目 **tingye-ios（听页）** v31「暖纸」设计系统打造的**阅读知识库 app**，可通过三种方式使用/发布到 Mistral：

| 方式 | 说明 | 安装/访问 |
|---|---|---|
| **Mistral Vibe 插件** | 书库/摘记/阅读统计 skills + 暖纸设计系统 knowledge | 复制 `plugin/tingye-reader/` 到 `~/.vibe/plugins/`，或 `vibe plugin install <本仓库 git 地址>` |
| **Web App（GitHub Pages）** | 暖纸风格五屏 UI（书房/书库/阅读/摘记/我的），开箱即用 | `https://shatianrui.github.io/tingye-vibe-app/` |
| **Mistral Studio App（已 publish 到 Vibe 目录）✅** | 全栈 app（FastAPI 同时伺服暖纸前端 + `/api/*`），已部署并发布到 Vibe App Catalog（entry `01a2abfe-65dd-759b-978f-a59d83acc293`，workspace 可见） | https://a3767222-tingye-app-production-89e28c45-d370-4aa5-80c7-de46b98f.apps.mistral.run/ （登录后访问），Vibe Work 应用目录可见，详见 `docs/DEPLOY.md` |

设计资产：`docs/DESIGN.md`（设计总稿）、`docs/tokens.json`（机器可读令牌，含日/夜色板、圆角、间距、8 色阅读纸）。

## 功能

- 书房首页：续读卡（陶土进度条）+ 今日统计（StatBlock 三联）+ 今日一句 + 专注会话启停
- 书库：添加/导入（TXT/Markdown/EPUB）/搜索/隐藏/删除书籍、阅读进度（百分比/章节/页码）、**读听位置分离**（章+句协议，沿用 tingye）
- 阅读与听书：8 色阅读纸、字号/行距、目录、前后翻章、书内搜索（200 命中上限）、句子摘记、Web Speech 逐句跟读（倍速/睡眠定时/迷你播放器）
- 摘记：划线/书签（章节+引文+笔记），Markdown 导出
- 我的与统计：今日/本周/累计分钟、连续天数、每日目标、月历热力格（纯阅读会话口径）、JSON 快照备份导出/恢复

## 设计系统（暖纸 · Warm Paper）

纸 `#FAF9F5` / 墨 `#191817` / 发丝线 `#E6E3D9` / **陶土 `#D97757`（唯一品牌色，每屏 ≤2 处面）**；宋体标题 + 系统体控件 + 等宽数字；圆角 14/16/10/8；间距 4–48；先发丝线后阴影；动效 pressSpring(0.32/0.86)。完整规范见 `docs/` 与插件 knowledge `warmpaper-design-system`。

## 本地运行

```bash
# Web 静态预览（自动启用演示数据）
open index.html            # 或 python -m http.server

# 本地全栈 API + 前端预览
pip install -r studio/apps/api/requirements.txt
PYTHONPATH=studio/apps uvicorn api.main:app --reload --port 3000

# Studio app 本地开发（需要 mistral CLI + Docker 可选）
cd studio && mistral dev   # 见 docs/DEPLOY.md

# Vibe 插件数据 CLI
PYTHONPATH=plugin/tingye-reader/python python -m tingye_store list-books
```

## 发布到 Mistral 官方渠道

见 [`docs/DEPLOY.md`](docs/DEPLOY.md)：`mistral login` → `mistral init/deploy` → `mistral apps publish`，app 即进入 Vibe Work 的应用目录。

## 致谢

设计语言来自 [tingye-ios](https://github.com/shatianrui/tingye-ios)（MIT）：v31「暖纸」DESIGN.md、v29 design-spec.json、Theme.swift。

MIT License
