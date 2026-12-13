# Agent Session Namer 3.2 · 回归记录

本次以 [trimbit 的 PR #1](https://github.com/wujiawei981174888-blip/agent-session-namer/pull/1) 的 `9851ed0` 为基础，在 Windows 11 x64 上用新构建和隔离目录复测。使用虚构任务和本地模拟模型，不以模型目录结果推断推理权限或实际计费。

## 可复现测试

从仓库根目录执行，无需安装 npm 依赖。

```sh
npm run build
npm test
git diff --exit-code -- plugins .agents .claude-plugin .codebuddy-plugin .minimax-plugin .zcode-plugin
```

分别从 Git 暂存区按 Windows 自动换行配置检出到新的含中文路径目录。每个版本独立构建并通过对应 Node 运行 npm test。比较构建前后的 65 个包文件和市场文件。

| Windows Node.js | 通过 | 失败 / 跳过 | 构建差异 |
| --- | --- | --- | --- |
| 20.20.2 | 31 | 0 / 0 | 0 |
| 22.16.0 | 31 | 0 / 0 | 0 |
| 22.24.0 | 31 | 0 / 0 | 0 |
| 24.22.0 | 31 | 0 / 0 | 0 |

测试使用 Node 自带的文件发现机制。Git 固定源码与产物的文本换行。OpenCode 安装器逐文件检查、复制并记录摘要，未再走 Windows Node 22.24.0 曾异常退出的递归 cpSync 路径。CI 配置覆盖 Windows 和 macOS 的 Node 20、22、24，具体运行状态以 GitHub Actions 为准。

## 本轮 Windows 集成验证

| 路径 | 实测结果 | 边界 |
| --- | --- | --- |
| Codex 0.174.0-alpha.17 | 在临时 CODEX_HOME 安装并审核 Hook，真实 exec 自动触发。app-server 回读离线标题「星河游记-验证自动改名」和独立模型标题「星河游记-优化地图缩放」 | 请求仅发往本地模拟 Responses 服务。未目视验收桌面侧栏 |
| Codex 跨模式 | 独立引擎成功写入后用原生接口手改，切换 host + dynamic + protect，再经安装包 Hook 和标准输入执行改名，返回 changed，回读保留手动名 | 第二轮使用合成 Hook 事件，未要求线上模型自主调用工具 |
| Antigravity | agy 在独立目录安装并列出插件。合成 PreInvocation 经本机模拟 ConversationService 读、复查和写入。后续步骤不重复调用，host 和独立引擎都保留手动名 | 未改动真实会话 |
| OpenCode 1.19.6 | 本机 CLI 安装目录检查通过。真实 1.19.6 SDK 连接回环模拟会话服务，收到 GET、GET、PATCH。手改后下一轮仅 GET。v2 的 title、prompt 和事件订阅用测试替身验证 | 独立冷启动目录的 CLI run 和 session list 超时，未验证真实侧栏及 v2 宿主 |
| MiniMax 桌面及 CLI、WorkBuddy、ZCode | 执行四个生成包，检查跟随模式注入和离线建议。临时 CLI 模拟提供商、模型 ID、标准输入及 ZCode 选模不一致拒绝逻辑 | 未验收真实宿主自动触发、在线推理或桌面展示 |
| 面板 | 无头 Chromium 打开和刷新不请求模型。单端按钮只查询一端，全局按钮查询六端。配置保存、重载及回滚通过，手机宽度 390 像素未横向溢出 | 测试使用隔离设置。目录查询仅由按钮触发 |
| 生命周期 | 关闭一个标签后另一个仍可用，刷新成功。关闭最后一个标签后 8.6 秒退出。模拟渲染进程崩溃后 8.7 秒退出。点击结束设置也正常退出 | 均为本轮观察值 |

全局按钮在本机环境返回 Codex 11、Antigravity 20、OpenCode 13、MiniMax 3、WorkBuddy 12、ZCode 5 个候选。OpenCode 使用隔离配置。结果受版本、配置和账号影响，不代表每项均已发起推理。

## 升级与保护验收

- 迁移测试包括旧版 codex 和 native 路由、独立模型、附加提示词、未来平台、未识别字段及禁用项。模拟旧面板漏传字段，保存和回滚后检查原始字节备份及实际生效值。
- 对同一会话发出连续请求，验证旧请求、并发改名和重复轮次不会重复覆盖。另测首次生成期间手改、后续手改及跨引擎切换。
- 安装测试覆盖同名技能冲突、原文件已修改、保留目录中的无关文件与重复刷新。测试不要求使用日常配置，不访问付费模型。

[3.1 的原始测试记录](https://github.com/wujiawei981174888-blip/agent-session-namer/blob/9851ed0ceb599b3305eca28a2d3905f755848bbf/TESTING.md) 可供对照。旧版 macOS 结果不作为本次 Windows 实测。
