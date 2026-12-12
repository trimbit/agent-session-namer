# 测试与验证记录（v3.0 · Node.js）

## 自动化测试

使用 Node.js 20+ 原生 `node:test` 运行 `npm test`（无需安装任何依赖）：

- `tests/core.test.mjs`：2.x→3.0 配置迁移、非法参数拦截、原子读写、寒暄/敏感词过滤、带连字符仓库名与通用子目录提取、`|` 分隔与 `-` 兼容解析、离线规则与本机回环 OpenAI API、Codex `config.toml` 自定义 provider（含 `http_headers`）解析。
- `tests/hook_panel.test.mjs`：Codex / Antigravity `host` 模式注入（含内置 `rename` 命令且不泄露原始 prompt）、Antigravity `PreInvocation` 0-based `invocationNum` 门控与多轮去重、Antigravity `ConversationService` 改名/手改保护/子会话跳过、Codex RPC 改名/并发与手改保护、Panel 安全头校验/乐观锁/回滚上一版/模型读取错误透传、以及 `plugins/codex` 与 `plugins/antigravity` 打包同步与真实子进程执行。

## 本机实测边界（macOS）

| 能力 | 实测方式 | 结果 | 仍待实测 |
| --- | --- | --- | --- |
| `npm run build` & `npm test` | macOS Node.js 20+ | 全部通过 | Windows 实机回归 |
| Codex `model/list` | 调用 `clients.mjs` 的 `listModels("codex")` 连本机 `codex app-server` | 返回本机可用模型列表 | Codex 桌面端新会话自动触发 UI 验收 |
| Antigravity `agy models` | 调用 `clients.mjs` 的 `listModels("antigravity")` 连本机 `agy` | 返回本机可用模型列表 | Antigravity 桌面端插件安装后全流程 UI 验收 |
| Antigravity `ConversationService` | 只读调用 `GetConversation` 验证响应结构与字段 | HTTP 200，顶层含 `annotations.title`、`metadata`、`state` | 未改动当前会话标题（只读验证） |
| Panel HTTP 服务 | 启动 `panel.mjs` 并请求 `/load`、`/models`、`/save`、`/restore` | 全部按预期响应并正常退出 | 浏览器视觉走查（Windows/macOS） |
