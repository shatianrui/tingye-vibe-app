# 发布到 Mistral（Studio App → Vibe 应用目录）

官方流程（docs.mistral.ai/studio/apps）：用 Mistral CLI 创建、部署，再 `publish` 到 Vibe 目录。

> 前置：安装 Mistral CLI（仅 macOS/Linux 二进制，Windows 请在 WSL2 中安装）：
> `curl -fsSL https://mistral.ai/cli/install.sh | bash`，并把 `~/.mistral/bin` 加入 PATH。

```bash
# 1. 登录（浏览器授权；publish 只认登录会话，API key 不行）
mistral login

# 2. 进入本仓库 studio 目录（已有 mistral.json 骨架），或重新脚手架：
cd studio
# 可选：mistral init tingye-vibe-app --preset app   # 生成官方标准结构后再把 apps/ 覆盖进去

# 3. 部署（推送到 GitHub 后由平台构建；也可用 --from-disk 直接上传）
git remote add origin https://github.com/shatianrui/tingye-vibe-app.git
git add -A && git commit -m "feat: tingye vibe app" && git push -u origin main
mistral deploy            # 首次会选择 organization / workspace，并写入 mistral.json 绑定

# 4. 发布到 Vibe 应用目录（App Catalog）
mistral apps publish      # 默认 production 别名；--alias 指定其他别名
# 之后在 Vibe Work（chat.mistral.ai）的应用目录里即可找到「听页·阅读知识库」

# 5. 更新
# 改代码 → commit → push → mistral deploy → (如改了标题/可见性) mistral apps publish
```

注意事项：

- 组织计划需包含 Apps（Free / 不带 pay-as-you-go 的 Pro、Max、Team 看不到创建权限）。
- 平台通过 GitHub 连接克隆仓库：需安装 [Mistral GitHub App](https://github.com/apps/mistralai) 并授权本仓库。
- 密钥（如 MISTRAL_API_KEY）不要提交，在 Studio app 的 **Secrets** 页配置。
- `mistral apps unpublish` 可下架目录条目（不停止部署）。

## 同时发布 Vibe 插件

仓库内 `plugin/tingye-reader/` 是 Agent Plugins 1.0 格式插件：

```bash
# 安装到本机 Vibe
cp -r plugin/tingye-reader ~/.vibe/plugins/
# 或从 git 安装
vibe plugin install https://github.com/shatianrui/tingye-vibe-app#plugin/tingye-reader
```

## ✅ 已完成的官方发布（2026-12-25）

通过 GitHub Codespace + Mistral CLI v0.26.1 完成（Windows 本机无 CLI，用 Codespace 跑 linux 二进制；`mistral login --insecure-storage` + SSH 隧道转发 OAuth 回调）：

- **App**：`tingye-app`（id `01a2abcb-d93a-760c-8f9a-d4982ffd9e3b`），组织 RUIXINFOOD / Default Workspace
- **线上地址**：https://a3767222-tingye-app-production-89e28c45-d370-4aa5-80c7-de46b98f.apps.mistral.run/
- **Studio**：https://console.mistral.ai/apps/01a2abcb-d93a-760c-8f9a-d4982ffd9e3b
- **Published to Vibe**：catalog entry `01a2abcf-1117-744b-b272-315f432062d3`，visibility = workspace —— 在 Vibe Work（chat.mistral.ai）登录同一账号即可在应用目录看到「tingye-app」
- 部署方式：`mistral deploy --from-disk`（最小 capabilities：base/core + backend/fastapi + deployment/apps，单 api 模块同时伺服 / 静态暖纸前端与 /api/* 后端）
- 网关默认要求登录会话（session_expired 即服务正常、需登录访问）

## v1.1（2026-12-25，对照 tingye-ios 修复完善）

- 新 app id `01a2abcb-d93a-760c-8f9a-d4982ffd9e3b`，URL https://a3767222-tingye-app-production-89e28c45-d370-4aa5-80c7-de46b98f.apps.mistral.run/ ，catalog entry `01a2abcf-1117-744b-b272-315f432062d3`
- 新增：导入 TXT/EPUB（服务端解析章节正文）、阅读器（8 纸色/字号/行距/目录）、书内搜索（200 上限）、听书（Web Speech 逐句跟读/倍速/睡眠定时/迷你播放器/读听分离）、备份快照导出恢复、每日目标、月历统计、隐藏书籍、深色模式完整 tokens
- 插件 tingye-reader 同步 v1.3.0（import-book / chapter / search / backup-export|import / set-goal / hide；API 新增 GET /api/sessions、GET /api/stats/export、云听书 GET|POST /api/tts/config、POST /api/tts/synthesize）

## 可见性（visibility）说明（2026-12-25）

- 当前 entry `01a2abfe-65dd-759b-978f-a59d83acc293`，visibility = **workspace**（继承自 app；PATCH space/entry 的 visibility 字段为只读，CLI 与公开 API 均不提供修改接口）
- 提升到 **organization** 只能在 Studio 网页 UI 操作：console.mistral.ai → 组织 RUIXINFOOD → Default Workspace → Apps → tingye-app → Settings → Visibility → 选 Organization（需要 Organization/Workspace admin 权限）
- 改完后在本目录跑 `mistral apps unpublish && mistral apps publish` 刷新目录条目（entry 会继承新 visibility）
- 认证要点（供脚本复用）：api.mistral.ai 的 /v1/spaces、/v1/catalog/entries 需要 `Authorization: Bearer <idToken>` + `x-external-organization-id` + `x-external-workspace-id` 三个头
