# 测试与验证记录（v3.1 · Node.js）

## 自动化测试

使用 Node.js 20+ 原生 `node:test` 运行 `npm test`（无需安装任何依赖）：

- `tests/core.test.mjs`：2.x→3.0 配置迁移、非法参数拦截、原子读写、寒暄/敏感词过滤、带连字符仓库名与通用子目录提取、`.git` 仓库根与 Git Worktree（`.git` 文件 `gitdir:`）项目名识别、`|` 分隔与 `-` 兼容解析、离线规则与本机回环 OpenAI API、Codex `config.toml` 自定义 provider（含 `http_headers`）解析，以及 `diagnoseClients()` 脱敏诊断。
- `tests/hook_panel.test.mjs`：Codex / Antigravity `host` 模式注入（含内置 `rename` 命令且不泄露原始 prompt）、Antigravity `PreInvocation` 0-based `invocationNum` 门控与多轮去重、Antigravity `ConversationService` 改名/手改保护/子会话跳过、Codex RPC 改名/并发与手改保护、脱敏最近命名记录（`recent-<app>.json` 上限 10 条且不落盘原始 prompt）、Panel 安全头校验/乐观锁/回滚上一版/模型读取错误透传/`/load` 返回 `recentActivity`、`node hook.mjs doctor` 诊断 CLI（零密钥输出与坏配置降级）、以及 `plugins/codex` 与 `plugins/antigravity` 打包同步与真实子进程执行。
- `tests/opencode.test.mjs`：`opencode run --format json` NDJSON 解析、OpenCode `applyRename` 手改保护与 `parentID` 子代理跳过、OpenCode v2 `setup(ctx)` 的 `title`/`prompt` 钩子与 `session.updated` 事件记录、以及 `plugins/opencode` 打包同步与隔离 `installLocal` 校验。

## 双系统 CI（GitHub Actions）

`.github/workflows/ci.yml` 在每次推送与 PR 时自动运行于 `macos-latest` 与 `windows-latest`（Node.js 20 & 22）：
1. 执行 `node build.mjs` 重新生成打包产物；
2. 校验 `git diff --exit-code plugins .agents` 确保打包同步无漂移；
3. 执行 `npm test` 跑完所有跨平台单测。

## 常用运维与验证命令

- `npm run doctor`（`node hook.mjs doctor`）：一键输出脱敏 JSON 诊断摘要（配置有效性、双端 CLI 可达性、插件目录安装情况、最近错误与记录计数）。
- `npm run install:local`（`node scripts/install-local.mjs`）：一键重新构建并在 macOS / Windows 上安装或刷新本机 Codex 与 Antigravity 插件。

## 本机实测边界（macOS）

| 能力 | 实测方式 | 结果 | 仍待实测 |
| --- | --- | --- | --- |
| `npm run build` & `npm test` | macOS Node.js v26.8.1 | 25/25 全部通过（含三端打包同步与跨平台校验） | Windows 实机回归 |
| OpenCode `models`、`client` 模式 & v2 原生插件 | 本机 `opencode models`、`opencode run --archived --format json`（`opencode/deepseek-v4.1-flash-free`），以及隔离 `HOME` 下真实 `opencode v2.5.1` 自动加载 `agent-session-namer.js` | 返回 21 个模型；2.9s 真实生成 `agent-session-namer-适配OpenCode原生标题钩子`；隔离实机无错触发 `native_title_hook` | 交互式 OpenCode 侧栏最终标题 UI 走查 |
| Codex `model/list` & `client` 模式 | 本机 `codex app-server` + `codex exec`（`magpie` 自定义 provider 含 `http_headers` 隔离 `CODEX_HOME`，`workbuddy/deepseek-v4.1-flash`） | 返回 10 个模型；2.9s 真实生成 `agent-session-namer-纯Node.js重构双端适配` | Codex 桌面端新会话自动触发 UI 验收 |
| Antigravity `agy models` & `client` 模式 | 本机 `agy models` + `agy --print=...`（`gemini-4-hydrogen-low`） | 返回 20 个模型；5.6s 真实生成 `agent-session-namer-增加诊断命令与双端CI` | `PreInvocation` Hook 进程环境变量在桌面端是否继承本地 API |
| Antigravity `PreInvocation` + `rename` | 本机实装插件触发 `PreInvocation` Hook 并执行 `hook.mjs rename antigravity` | 返回 `status: "applied"`，当前会话侧栏标题真实更新成功 | 桌面端多轮动态模式与手改保护 UI 走查 |
| 本地热更新（`npm run install:local`） | 一键 `build` 并刷新 Antigravity + Codex + `agy plugin validate --strict` | 双端刷新成功，严格清单校验通过 | Windows 实机重装走查 |
| Panel HTTP 服务 | 启动 `panel.mjs` 并请求 `/load`、`/models`、`/save`、`/restore` | 全部按预期响应（含 `recentActivity`）并正常退出 | 浏览器视觉走查（Windows/macOS） |
| 诊断 CLI（`npm run doctor`） | 执行 `node hook.mjs doctor` | 输出脱敏 JSON 摘要，坏配置优雅返回 `ok: false` | Windows 实机路径走查 |
