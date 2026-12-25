# 听页·阅读知识库 · tingye-reader（Mistral Vibe 插件）

参考开源项目 **tingye-ios（听页）** 的「暖纸」设计系统设计的个人阅读知识库 app，以 **Agent Plugins 1.0** 格式发布到 Mistral Vibe。

- 设计来源：https://github.com/shatianrui/tingye-ios（v31 暖纸 DESIGN.md + v29 design-spec.json + Theme.swift）
- 安装位置：`~/.vibe/plugins/tingye-reader/`（用户全局，Vibe 启动自动加载）

## 包含什么

```
tingye-reader/
├── plugin.json                 # Agent Plugins 1.0 清单 + ai.mistral.vibe 扩展
├── DESIGN.md                   # 设计总稿（主张/架构/tokens/逐屏/纪律）
├── app-preview/index.html      # 暖纸风格四屏 Web 原型（浏览器直接打开，可切日夜）
├── libraries.json              # 挂到 PYTHONPATH 的 Python 库
├── python/tingye_store/        # 本地 JSON 存储（library/notes/sessions）
├── skills/
│   ├── warmpaper-design/       # 按暖纸设计系统做界面设计/原型
│   ├── library/                # 书库：添加/搜索/进度/读听分离位置/删除
│   ├── notes/                  # 摘记：划线/书签/导出 Markdown
│   └── reading-session/        # 阅读会话与统计（今日/连续天数/累计）
└── ai.mistral.vibe/
    ├── knowledge/
    │   ├── warmpaper-design-system/   # 完整设计规范 + tokens.json + components.md
    │   └── reader-data-model/         # 数据模型 schema 与统计口径
    └── agents/
        └── librarian.toml          # 子代理「司书 · Librarian」
```

## 用法

在 Vibe 会话中：

- `/tingye-reader:library` — 管书库
- `/tingye-reader:notes` — 管摘记
- `/tingye-reader:reading-session` — 阅读计时与统计
- `/tingye-reader:warmpaper-design` — 按暖纸系统设计界面
- 唤起子代理 `tingye-reader:librarian` — 「帮我把今天读的进度记一下」

数据文件：`~/.vibe/plugins/tingye-reader/data/{library,notes,sessions}.json`
（命令行也可直接操作：`python -m tingye_store list-books` 等）

## 设计系统速览（暖纸）

纸 #FAF9F5 / 墨 #191817 / 发丝线 #E6E3D9 / **陶土 #D97757（唯一品牌色，每屏 ≤2 处面）**；宋体标题 + 系统体控件 + 等宽数字；圆角 14/16/10/8；间距 4–48；先发丝线后阴影；陶土按钮每屏 1 个。完整令牌见 `ai.mistral.vibe/knowledge/warmpaper-design-system/tokens.json`。

## 验证

```bash
python -m json.tool plugin.json > /dev/null && echo "plugin.json OK"
python -m tingye_store init          # 初始化数据目录
python -m tingye_store stats         # 应输出今日 0 分钟等统计
```
