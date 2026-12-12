# Agent Session Namer · 会话命名插件（v3.0 · Node.js）

面向 **Codex** 与 **Antigravity** 的零依赖会话自动命名插件，原生适配 **macOS** 与 **Windows**。默认跟随当前对话模型（`host`），支持一键读取本机可用模型并切换为后台轻量模型静默改侧栏标题。

- **零第三方依赖**：纯 Node.js（ESM `.mjs`，要求 Node 20+），无 `node_modules`、无常驻守护进程、不改客户端数据库。
- **双端真改侧栏**：
  - **Antigravity**：通过本机 `ConversationService`（`GetConversation` / `UpdateConversation`）读写当前会话 `annotations.title`，自动跳过子代理会话并保护手动标题。
  - **Codex**：通过 `codex app-server` JSON-RPC（`thread/read` / `thread/name/set`）读写当前会话标题，支持自定义 `model_providers`（含 `http_headers` 隔离传递）。
- **智能项目识别**：自动向上探测 `.git` 仓库根目录名（同时支持普通 `.git` 目录与 Git Worktree 的 `.git` 文件 `gitdir:` 解析），在子目录或 worktree 中也能准确提取项目名。
- **默认零额外调用**：`host` 模式在首轮明确任务时由 Hook 注入命名规则及插件自带的安全 `rename` 命令，由当前对话模型顺手完成改名（Codex 下请求沙箱外提权执行以连通 `codex app-server`，提权被拒或受限时自动回退为建议标题）。

## 命名引擎

| 引擎 | 说明 | 是否额外计费 | 侧栏改名方式 |
| --- | --- | --- | --- |
| `host`（默认） | 跟随当前对话模型，首轮注入规则 | 否 | 对话模型执行内置 `hook.mjs rename`（沙箱受限时附建议标题） |
| `client` | 指定本端轻量模型（`codex exec --ephemeral` / `agy --print`） | 是 | 后台异步 worker 静默更新侧栏，不污染主对话上下文 |
| `api` | 自定义 OpenAI 兼容 `/chat/completions`（HTTPS 或本机 HTTP） | 视接口 | 后台异步 worker 静默更新侧栏 |
| `local` | 纯离线规则按别名与首句截取，不联网 | 否 | 后台异步 worker 静默更新侧栏 |

## 安装

需要 `PATH` 中可用的 **Node.js 20+**。插件名为 `agent-session-namer`，Codex 市场名为 `session-namer`。

### 一键本地构建并安装（推荐源码开发/更新）

在仓库根目录执行一条命令即可完成构建并自动检测安装/刷新本机已有的 **Codex** 与 **Antigravity** 插件（支持 macOS 与 Windows）：

```bash
npm run install:local
```

### Codex（macOS / Windows）

```bash
codex plugin marketplace add wujiawei981174888-blip/agent-session-namer
codex plugin add agent-session-namer@session-namer
```

本地源码安装可在仓库根目录执行 `codex plugin marketplace add .` 后再执行第二行。安装后到 Codex 的 Hooks 设置审核并启用插件。移除命令：`codex plugin remove agent-session-namer@session-namer`。

### Antigravity（macOS / Windows）

将 [plugins/antigravity](plugins/antigravity) 目录放入 Antigravity 插件发现路径（如 `~/.gemini/config/plugins/agent-session-namer/`）或在插件设置中导入该目录并启用。

> 若从桌面图标启动客户端时系统 `PATH` 未包含 Homebrew `node`，请在系统环境或客户端设置中确保 `node` 可被发现。

## 环境诊断

随时运行零密钥诊断命令检查配置有效性、客户端 CLI（`codex` / `agy`）、双端插件安装状态及最近 Hook 异常：

```bash
npm run doctor
# 或直接运行：
node hook.mjs doctor
```

输出为干净的 JSON 摘要，绝不包含 Token、API Key、请求头或对话内容。

## 打开设置面板

在已启用插件的对话中输入 **用 session-settings 打开会话命名设置**，或从源码目录直接启动：

```bash
node panel.mjs
```

- 仅绑定 `127.0.0.1` 随机端口，使用一次性 URL fragment 令牌并严格校验 `Host`、`Origin`、`X-ASN` 与 CSP；关闭页面后自动退出。
- 仅在点击 **读取可选模型 / 读取两端模型** 时分别调用 `codex app-server (model/list)` 与 `agy models`，绝不在打开或保存时静默拉取。
- 每次保存自动备份上一版到 `settings.previous.json`，支持乐观锁冲突拦截与面板内一键 **回滚上一版**，并在各端页签展示最近 Hook 异常诊断。
- 内置 **最近命名记录** 卡片：展示各端最近 10 条脱敏命名动态（时间、客户端、状态、引擎与标题，来自 `recent-<app>.json`），不保存任何原始 prompt 或敏感凭据。

## 配置

配置文件位于 `~/.agent-session-namer-plugin/settings.json`（可用环境变量 `ASN_HOME` 覆盖），示例见 [settings.example.json](settings.example.json)。从 2.x 升级时会自动将旧引擎名 `codex` / `native` 映射为 `client`，保留已有别名与偏好。

- `template`：必须包含且仅包含一个 `{task}`，可选 `{project}`、`{app}`。
- `frequency`：`once`（默认，首次明确任务命名一次）或 `dynamic`（每轮更新，检测到手动修改侧栏标题后自动停手）。
- `protect`：默认 `true`，改名前比对插件上次写入的标题，防止覆盖用户手工改名。
- `aliases`：仓库名/关键词到正式项目名的映射，全局共用；支持带连字符的项目名（如 `agent-session-namer`）。

## 开发、测试与 CI

修改根目录核心文件（`core.mjs`、`clients.mjs`、`hook.mjs`、`panel.mjs`、`panel.html`、`*-skill.md`）后运行：

```bash
npm run build         # 同步生成 plugins/codex 与 plugins/antigravity
npm test              # 使用 Node 原生 node:test 跑全部单测与打包一致性检查
npm run doctor        # 检查本机配置、客户端 CLI、插件安装状态与最近异常
npm run install:local # 重新构建并一键安装/刷新本机双端插件
```

仓库配置了 GitHub Actions 双系统 CI（`.github/workflows/ci.yml`），在 `macos-latest` 与 `windows-latest` × Node 20 / 22 矩阵上自动执行 `node build.mjs`、校验 `plugins` 与 `.agents` 打包产物无漂移，并运行 `npm test`。

详细验证记录见 [TESTING.md](TESTING.md)。

## 许可证

本项目采用 [GNU 通用公共许可证第 3 版](LICENSE)（`GPL-3.0-only`）。
