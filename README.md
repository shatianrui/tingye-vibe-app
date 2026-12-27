# 听页·Vibe App · Tingye Vibe App

参考开源项目 **tingye-ios（听页）** v31「暖纸」设计系统打造的**阅读知识库 app**，可通过三种方式使用/发布到 Mistral：

| 方式 | 说明 | 安装/访问 |
|---|---|---|
| **Mistral Vibe 插件** | 书库/摘记/阅读统计 skills + 暖纸设计系统 knowledge | 复制 `plugin/tingye-reader/` 到 `~/.vibe/plugins/`，或 `vibe plugin install <本仓库 git 地址>` |
| **Web App（GitHub Pages）** | 静态浏览器界面，含本地演示书库 | `https://shatianrui.github.io/tingye-vibe-app/` |
| **Mistral Studio App（已 publish 到 Vibe 目录）✅** | 全栈 app（FastAPI 同时伺服暖纸前端 + `/api/*`），已部署并发布到 Vibe App Catalog（entry `01a2abfe-65dd-759b-978f-a59d83acc293`，workspace 可见） | https://a3767222-tingye-app-production-89e28c45-d370-4aa5-80c7-de46b98f.apps.mistral.run/ （登录后访问），Vibe Work 应用目录可见，详见 `docs/DEPLOY.md` |

设计资产：`docs/DESIGN.md`（设计总稿）、`docs/tokens.json`（机器可读令牌，含日/夜色板、圆角、间距、8 色阅读纸）。

## 功能

- **书库**：开屏恢复上次阅读。书籍与漫画独立筛选、排序和切换列表／网格，支持分组、隐藏、详情和读完标记。
- **导入与传书**：TXT、EPUB、MOBI／AZW／AZW3、HTML、Markdown、DOCX、PDF、CBZ／CBT／图片 ZIP。支持多文件导入、逐项结果、文件链接、WebDAV、OPDS 1／2 和 15 分钟 WiFi 上传链接。SMB 共享可先挂载到操作系统，再通过文件选择器导入。
- **阅读**：连续滚动、分页、原书图文、PDF 与漫画原页缩放、目录、书内搜索、独立纸色、字号、行距和本地字体导入。原书图文保留图片与常见 HTML 结构，正文使用听页排版。扫描 PDF 可以阅读原页，朗读需要文本层。
- **听书**：独立读听位置、逐句朗读、跳句、独立目录、跟读、变速、定时和迷你播放器。支持浏览器系统声音、智谱 GLM、MiniMax、Azure、ElevenLabs、Gemini 和 OpenAI 兼容服务。云语音由浏览器直连，依赖服务侧 CORS；密钥只保留在当前标签页内存。
- **摘记与统计**：按书查看划线、笔记与书签，支持定位原文及 Markdown 导出。阅读与听书分别计时，提供月历、目标、专注会话、分时段记录和 CSV 导出。
- **备份与隐私**：网页整库快照可导出与合并恢复。可导入 iOS 的 JSON 单书包、旧版 iCloud JSON 快照和新版 LZFSE 整库 `.tybackup`。同一部署中的浏览器共享服务器书库及读听位置。

## 外观

对照 [tingye-ios 源码](https://github.com/shatianrui/tingye-ios/blob/ec1e1b61b24d4afee46ad40fabfd1fb40455d3f7/Tingye/Theme.swift) 迁移 12 套外观。

| 系列 | 主题 |
| --- | --- |
| 基础 | 赤陶书刊、苔庭、铅字、夜航 |
| 精品 | 波尔多、凡尔赛、塞纳河、午夜巴黎 |
| 漫画 | 热血少年、少女星光、暗夜推理、波普涂鸦 |

夜航、午夜巴黎、暗夜推理固定深色。其他主题可选择日间、夜间或跟随系统。阅读纸可独立选择或跟随主题，支持浅纸常亮和旧网页纸色设置。

## 网页运行范围

完整功能使用 Studio 或本地 FastAPI 服务。静态页面以浏览器存储运行演示书库，可以导入 TXT 和 Markdown 文本。后端单文件导入上限 64 MiB，备份上限 256 MiB。

如需网页书库锁，为部署配置私有环境变量 `TINGYE_APP_PASSWORD`，然后通过「我的 → 锁定书库」锁定当前浏览器。开启书库锁时，上传令牌仍可用于仅上传的页面。Studio 的外部访问仍受其登录网关控制。

iCloud 自动同步、Face ID／Touch ID、原生 Readium 排版引擎与 iOS 原生系统集成属于 iOS 版本。网页端的媒体按键、后台朗读和远程文件访问受设备浏览器与服务配置约束。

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
