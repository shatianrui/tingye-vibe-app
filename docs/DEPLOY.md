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
