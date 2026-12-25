# 听页·Vibe App · Tingye Vibe App

参考开源项目 **tingye-ios（听页）** v31「暖纸」设计系统打造的**阅读知识库 app**，可通过三种方式使用/发布到 Mistral：

| 方式 | 说明 | 安装/访问 |
|---|---|---|
| **Mistral Vibe 插件** | 书库/摘记/阅读统计 skills + 暖纸设计系统 knowledge | 复制 `plugin/tingye-reader/` 到 `~/.vibe/plugins/`，或 `vibe plugin install <本仓库 git 地址>` |
| **Web App（GitHub Pages）** | 暖纸风格四屏 UI，开箱即用 | `https://shatianrui.github.io/tingye-vibe-app/` |
| **Mistral Studio App（已 publish 到 Vibe 目录）✅** | 全栈 app（FastAPI 同时伺服暖纸前端 + `/api/*`），已部署并发布到 Vibe App Catalog（entry `01a2abcf-1117-744b-b272-315f432062d3`，workspace 可见） | https://a3767222-tingye-app-production-89e28c45-d370-4aa5-80c7-de46b98f.apps.mistral.run/ （登录后访问），Vibe Work 应用目录可见，详见 `docs/DEPLOY.md` |

设计资产：`docs/DESIGN.md`（设计总稿）、`docs/tokens.json`（机器可读令牌，含日/夜色板、圆角、间距、8 色阅读纸）。

## 功能

- **12 套应用主题**：对照 tingye-ios「设置 → 外观」，色板逐值取自其 `Theme.swift` —— 暖纸（默认）、赤陶书刊、苔庭、铅字、夜航、波尔多、凡尔赛、塞纳河、午夜巴黎、热血少年、少女星光、暗夜推理、波普涂鸦；夜航 / 午夜巴黎 / 暗夜推理始终深色
- 书房首页：续读卡（陶土进度条）+ 今日统计（StatBlock 三联）+ 今日一句
- 书库：添加/搜索/删除书籍、阅读进度（百分比/章节/页码）、**读听位置分离**（章+句协议，沿用 tingye）
- 阅读：点选句子创建**划线 / 书签 / 笔记**（重新进入本章自动回显划线）、目录、书内搜索（200 上限）
- 听书：**系统声音（离线 Web Speech）或云语音 API 双来源**——兼容 OpenAI `/audio/speech` 的自定义 TTS 服务（tingye-ios 同口径，用户自己的服务地址与密钥），逐句合成并预取下一句，失败自动回退系统声音；倍速（系统声音）、睡眠定时、**读听位置分离**（章+句协议）
- 摘记：划线/书签（章节+引文+笔记），Markdown 导出
- 阅读统计：今日/本周/累计分钟、连续天数、**逐次记录与 Markdown 导出**（纯阅读会话口径，沿用 tingye）、月历、每日目标

## 设计系统（暖纸 · Warm Paper）

纸 `#FAF9F5` / 墨 `#191817` / 发丝线 `#E6E3D9` / **陶土 `#D97757`（唯一品牌色，每屏 ≤2 处面）**；宋体标题 + 系统体控件 + 等宽数字；圆角 14/16/10/8；间距 4–48；先发丝线后阴影；动效 pressSpring(0.32/0.86)。完整规范见 `docs/` 与插件 knowledge `warmpaper-design-system`。

## 本地运行

```bash
# Web 静态预览
open index.html            # 或 python -m http.server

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
