# Agent Session Namer · 会话命名插件

按客户端安装插件。共享标题模板、项目别名和可选的模型配置。示例 **星河游记-地图缩放交互优化**。

**Codex 支持自动改侧栏标题。其他宿主提供标题建议**，自动建议和按需调用的区别见下表。插件不修改客户端数据库，不安装桌面程序、不注册登录启动项、不常驻监听。

## 打开设置面板 · 2.1

在已启用插件的对话里输入 **用 session-settings 打开会话命名设置**。也可以在宿主的技能列表选择 `session-settings`，具体快捷方式按客户端而定。面板通过插件技能启动，在支持的内嵌浏览器或本机默认浏览器打开。它不修改宿主自带的插件详情页。

从源码目录也可以手动打开，用 `python -I plugins/codex/skills/session-settings/panel.py`。其他宿主将路径里的 codex 换成相应目录。需要 Python 3.11 及以上，不需要额外依赖。安装更新后若未出现新技能，请重新加载插件或新建会话。Codex 可能要求重新审核更新的 Hook。

- 在全局默认中统一设置，或者点选某个平台并开启独立设置。仅为这一项选择不同的模型、语言、摘要长度、格式、提示词和命名频率。别名、API 地址与密钥变量全局共用。
- 自动预览使用离线规则，手动模型试写会显示确认框。仅试写示例文本，不改会话。选择恢复默认后仍要保存才生效。保存会保留上一份 settings.previous.json，发现配置文件已被另一窗口修改时拒绝覆盖。
- 默认仅首次命名。动态模式按最新消息生成，每轮可能产生费用。Codex 保护功能会在检测到已命名标题被修改后停止更新。关闭保护允许再覆盖。其他客户端仍只生成建议，MiniMax 桌面 Skill 用当前宿主模型。
- 设置页使用随机本机端口和一次会话凭证，只绑定 127.0.0.1。不要转发链接。关页或结束设置后退出，异常断开时最长约 150 秒空闲后退出，单次最长一小时。页面不含远程脚本、外部字体或埋点。

## 安装

仓库地址为 [wujiawei981174888-blip/agent-session-namer](https://github.com/wujiawei981174888-blip/agent-session-namer)。Hook 需要 PATH 中可用的 Python 3.11+，只用标准库。Skill 独立使用时不需要 Python。插件名为 `agent-session-namer`，市场名为 `session-namer`。

### Codex

```powershell
codex plugin marketplace add wujiawei981174888-blip/agent-session-namer
codex plugin add agent-session-namer@session-namer
```

也可解压源码，在仓库根目录执行 `codex plugin marketplace add .`，再执行第二行。到 Codex 的 Hooks 设置审核并信任插件，在新会话测试。已有旧版 user Hook 时先在设置中暂停旧入口，避免重复改名和重复计费。安装器不会自动改动旧版注册项。

首次收到明确任务后，异步等待约 8 秒，通过 Codex app-server 读取当前会话，再使用 thread/name/set 更新标题。生成期间发现标题已被改动会跳过，默认成功后不再对同一会话重复命名。无法辨别首次观察之前发生的手工改名。首次触发时以前约 90 秒为新会话起点。脚本不会批量改历史记录。

移除命令为 `codex plugin remove agent-session-namer@session-namer`。如果原先暂停了另一个命名入口，需要时可恢复它。

### 其他宿主

| 宿主 | 入口 | 实际行为 |
| --- | --- | --- |
| WorkBuddy | [.codebuddy-plugin 市场](.codebuddy-plugin/marketplace.json)，或 [单独目录](plugins/workbuddy) | UserPromptSubmit 生成候选，返回 systemMessage，具体展示看宿主 |
| ZCode | [.zcode-plugin 市场](.zcode-plugin/marketplace.json)，或 [单独目录](plugins/zcode) | UserPromptSubmit 生成候选，附加固定的可查询提示 |
| MiniMax Code Desktop | [桌面 V1 清单](plugins/agent-session-namer/.minimax-plugin/plugin.json) 和 [Skill](plugins/agent-session-namer/skills/session-title/SKILL.md) | 可用 Skill 按需生成，使用宿主模型。官方市场未上架 |
| MiniMax Code CLI | [.claude-plugin 市场](.claude-plugin/marketplace.json)，或 [单独目录](plugins/minimax-cli) | 支持插件市场的版本可通过 UserPromptSubmit 生成候选。本机构建不提供市场安装 |
| Antigravity | [独立插件目录](plugins/antigravity) | PreInvocation 候选适配，实际运行验收另行进行 |

在支持自定义市场的客户端添加相应市场，启用插件并按客户端要求审核 Hook。不能添加市场时，可以在宿主支持的情况下导入对应目录或单独导入其中的 `skills/session-title`。不要把其他平台的 Hook 导入当前宿主。**Skill 可以直接要求“用 session-title 给当前会话取名”**。宿主没有提供改名工具时仅输出一行建议供复制。不要把生成建议等同于改名成功。

非 Codex 的 Python Hook 将候选写到用户主目录下的 `.agent-session-namer-plugin/sessions/<客户端>/latest.json`。最新条目可能来自同客户端的另一场对话。Skill 默认只概括当前会话。Hook 接收的原始消息不另存，记录文件以会话 ID 的 SHA-256 命名，标题本身可能含敏感内容。

## 配置

默认离线规则，按首句和词典截取；不自动启用任何联网模型。要给 Codex 选用 GPT-6.2 Sol，可以从 [示例配置](settings.example.json) 开始，保存到用户目录的 `.agent-session-namer-plugin/settings.json`。配置目录可用环境变量 `ASN_HOME` 覆盖。Hook 每次触发读取配置，无需改 AGENTS.md。也可通过插件的 session-title 技能表达设置偏好。

- `engine` 选择 local、codex 或 api。单端覆盖用 `platforms`。codex 走当前机器已登录的 Codex CLI 临时只读调用，关闭嵌套 Hook。可设 model 和 effort。模型可用性由账号和服务商决定。
- `template` 必须包含一个 {task}，可选 {project} 与 {app}。aliases 为别名与项目名的映射。limit 控制摘要长度。style、extra 用于模型提示词，离线模式只支持极简长度控制。disabled 列表停用指定宿主的 Python Hook。
- api 要求 OpenAI 兼容的 Chat Completions，endpoint 指向 API 根地址，支持 HTTPS 或本机 HTTP，key_env 仅填写凭据环境变量名。不要把密钥写到仓库或配置中。
- 联网会发送当前任务文本片段、目录线索与命名指令，可能产生费用。敏感项目建议使用离线规则或禁用。内置敏感串过滤不能替代脱敏。非异步宿主上联网模式可能延迟发起对话。
- 首次只说“你好”时通常跳过。无法加载配置、超时等异常会在配置目录的 error-客户端.json 中留下错误类型，不阻止原任务。

## 开发

生成脚本把共享的 engine.py、handler.py 和技能打进独立目录，避免宿主只复制一个插件目录时找不到依赖。修改共享文件后运行 `python build.py`。各端安装与验证边界见 [测试说明](TESTING.md)。

参考 [Codex 插件](https://developers.openai.com/plugins/build/plugins)、[WorkBuddy 插件](https://www.workbuddy.cn/docs/cli/plugins)、[ZCode 插件](https://zcode.z.ai/cn/docs/plugin)、[MiniMax 插件规范](https://github.com/MiniMax-AI/minimax-code/blob/main/docs/plugins/package-format-v1.md)、[Antigravity 插件](https://antigravity.google/docs/build-plugins/)。
