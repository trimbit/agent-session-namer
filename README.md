# Agent Session Namer · 会话命名插件

默认跟随各客户端当前对话中选中的模型。共享标题模板、项目别名与可选的独立设置。示例 **星河游记-地图缩放交互优化**。

**拟题和写入侧栏是两步。** 默认模式由 Hook 把命名规则附加到当前轮次。客户端若提供当前会话改名工具，模型可使用它，否则仅在普通回复中给出建议标题。Hook 返回成功只表明已发出请求。客户端可能忽略附加内容，或需要手动启用插件。不改客户端数据库，不安装桌面程序，不注册启动项。

## 打开设置面板 · 2.3

1. 在某个客户端的「命名模型」栏点击 **读取可选模型**。也可在「全局默认」点击 **读取全部模型**，一次列出五端选项。
2. 从下拉框选择具体模型或「跟随当前会话模型」。选择会为该客户端建立独立设置。点击 **保存设置** 后生效，聊天本身的模型不变。
3. 页面不在打开、切换客户端、保存或命名时请求模型列表。只有点击按钮才向客户端读取。候选列表保留在当前页面内存中。下次打开只显示已保存的选项，需要时可重新读取。

| 客户端 | 读取来源 | 指定模型的命名方式 |
| --- | --- | --- |
| Codex | app-server 的 model/list | 已登录的 Codex CLI |
| Antigravity | agy models | agy --print |
| MiniMax | mcode provider list 与桌面配置的模型标识 | mcode exec |
| WorkBuddy | 随应用安装的 CLI 声明支持的选项，含自定义模型 | CLI --print |
| ZCode | 本地模型目录及所选套餐配置 | app-server 的 workspace/generateText |

读取列表不提交聊天内容、不试用模型，客户端可能自行联网更新目录。选项的实际可用性取决于账号、客户端登录状态、额度和安装版本。指定模型会额外提交任务片段给相应客户端，可能计费，也可能受到客户端 Hook 超时限制。内置 CLI 可能自行记录请求。部分客户端需要 Node.js 或已安装其对应 CLI。没有可用接口时可以继续跟随当前会话。插件不会替用户切换聊天模型或自动转向其他厂商。

在已启用插件的对话里输入 **用 session-settings 打开会话命名设置**。也可以在宿主的技能列表选择 `session-settings`，具体快捷方式按客户端而定。面板通过插件技能启动，在支持的内嵌浏览器或本机默认浏览器打开。它不修改宿主自带的插件详情页。

从源码目录也可以手动打开，用 `python -I plugins/codex/skills/session-settings/panel.py`。其他宿主将路径里的 codex 换成相应目录。需要 Python 3.11 及以上，不需要额外依赖。安装更新后若未出现新技能，请重新加载插件或新建会话。Codex 可能要求重新审核更新的 Hook。

- 在全局默认中统一设置，或者点选某个平台并开启独立设置。仅为这一项选择不同的模型、语言、摘要长度、格式、提示词和命名频率。别名、API 地址与密钥变量全局共用。
- 跟随当前 Agent 时，面板展示固定的模板示例。保存设置后可复制试写指令，在对应客户端通过 session-title 实际试写。选择独立模型时，自动预览使用离线规则，手动模型试写会显示确认框。保存会备份上一份配置，发现配置已被其他窗口修改时拒绝覆盖。
- 默认在首次任务明确时请求一次。动态模式每轮重新请求。独立引擎可能额外计费。跟随会话时，是否能保护手动标题取决于宿主是否向模型提供标题信息。升级时保留已有设置。如果之前选了离线规则，请把全局默认和需要修改的独立配置切换到「跟随当前 Agent」。
- 设置页使用随机本机端口和一次会话凭证，只绑定 127.0.0.1。不要转发链接。关页或结束设置后退出，异常断开时最长约 150 秒空闲后退出，单次最长一小时。页面不含远程脚本、外部字体或埋点。

## 安装

仓库地址为 [wujiawei981174888-blip/agent-session-namer](https://github.com/wujiawei981174888-blip/agent-session-namer)。Hook 需要 PATH 中可用的 Python 3.11+，只用标准库。Skill 独立使用时不需要 Python。插件名为 `agent-session-namer`，市场名为 `session-namer`。

### Codex

```powershell
codex plugin marketplace add wujiawei981174888-blip/agent-session-namer
codex plugin add agent-session-namer@session-namer
```

也可解压源码，在仓库根目录执行 `codex plugin marketplace add .`，再执行第二行。到 Codex 的 Hooks 设置审核并信任插件，在新会话测试。已有旧版 user Hook 时先在设置中暂停旧入口，避免重复改名和重复计费。安装器不会自动改动旧版注册项。

若需要由插件直接更新 Codex 侧栏，请在 Codex 的独立设置中选择 Codex CLI，并选用账号支持的模型。独立引擎由短时后台任务执行。首次收到明确任务后，异步等待约 8 秒，通过 Codex app-server 读取当前会话，再使用 thread/name/set 更新标题。生成期间发现标题已被改动会跳过，默认成功后不再对同一会话重复命名。无法辨别首次观察之前发生的手工改名。首次触发时以前约 90 秒为新会话起点。脚本不会批量改历史记录。

移除命令为 `codex plugin remove agent-session-namer@session-namer`。如果原先暂停了另一个命名入口，需要时可恢复它。

### 其他宿主

| 宿主 | 入口 | 实际行为 |
| --- | --- | --- |
| WorkBuddy | [.codebuddy-plugin 市场](.codebuddy-plugin/marketplace.json)，或 [单独目录](plugins/workbuddy) | UserPromptSubmit 附加标题规则 |
| ZCode | [.zcode-plugin 市场](.zcode-plugin/marketplace.json)，或 [单独目录](plugins/zcode) | UserPromptSubmit 使用 additionalContext |
| MiniMax Code Desktop | [桌面 V1 清单](plugins/agent-session-namer/.minimax-plugin/plugin.json) 和 [Skill](plugins/agent-session-namer/skills/session-title/SKILL.md) | 桌面插件通过 UserPromptSubmit 附加命名要求，也可按需调用 Skill |
| MiniMax Code CLI | [.claude-plugin 市场](.claude-plugin/marketplace.json)，或 [单独目录](plugins/minimax-cli) | 有插件市场的版本可使用 UserPromptSubmit。本机 CLI 构建未提供市场安装 |
| Antigravity | [独立插件目录](plugins/antigravity) | PreInvocation 注入命名要求 |

在支持自定义市场的客户端添加相应市场，启用插件并按客户端要求审核 Hook。不能添加市场时，可以在宿主支持的情况下导入对应目录或单独导入其中的 `skills/session-title`。不要把其他平台的 Hook 导入当前宿主。**Skill 可以直接要求“用 session-title 给当前会话取名”**。宿主没有提供改名工具时仅输出一行建议供复制。不要把生成建议等同于改名成功。

跟随会话时，插件只保存请求状态和可用的轮次标识，不记录消息和生成结果。独立引擎在非 Codex 客户端才会保存候选标题到 .agent-session-namer-plugin/sessions/<客户端>/latest.json。该条目可能来自其他会话。标题本身可能包含敏感信息。

## 配置

默认使用当前会话模型。不另行调用模型接口，命名要求会占用当前对话的上下文。要给 Codex 选用 GPT-6.2 Sol，可以从 [示例配置](settings.example.json) 开始，保存到用户目录的 `.agent-session-namer-plugin/settings.json`。配置目录可用环境变量 `ASN_HOME` 覆盖。Hook 每次触发读取配置，无需改 AGENTS.md。也可通过插件的 session-title 技能表达设置偏好。

- engine 默认 host。platforms 可针对单个客户端选择 host、local（离线截取）、native（客户端指定模型）、api 或 codex（仅 Codex）。其他客户端即使继承旧的 codex 设置也会改用本端模型。host 模式跟随宿主选中的模型，忽略独立模型名称。codex 走本机登录的 Codex CLI 临时只读调用，可设 model 和 effort，关闭嵌套 Hook。
- `template` 必须包含一个 {task}，可选 {project} 与 {app}。aliases 为别名与项目名的映射。limit 控制摘要长度。style、extra 用于模型提示词，离线模式只支持极简长度控制。disabled 列表停用指定宿主的 Python Hook。
- api 要求 OpenAI 兼容的 Chat Completions，endpoint 指向 API 根地址，支持 HTTPS 或本机 HTTP，key_env 仅填写凭据环境变量名。不要把密钥写到仓库或配置中。
- 独立联网引擎会发送当前任务文本片段、目录线索与命名指令，可能产生费用。敏感项目建议使用离线规则或禁用。内置敏感串过滤不能替代脱敏。非异步宿主上联网模式可能延迟发起对话。 跟随当前会话时，宿主按自己的方式处理当前消息和附加的标题偏好，请勿在规则和别名中填写秘密。
- 首次只说“你好”时通常跳过。无法加载配置、超时等异常会在配置目录的 error-客户端.json 中留下错误类型，不阻止原任务。

## 开发

生成脚本把共享的 engine.py、handler.py 和技能打进独立目录，避免宿主只复制一个插件目录时找不到依赖。修改共享文件后运行 `python build.py`。各端安装与验证边界见 [测试说明](TESTING.md)。

参考 [Codex 插件](https://developers.openai.com/plugins/build/plugins)、[WorkBuddy 插件](https://www.workbuddy.cn/docs/cli/plugins)、[ZCode 插件](https://zcode.z.ai/cn/docs/plugin)、[MiniMax 插件规范](https://github.com/MiniMax-AI/minimax-code/blob/main/docs/plugins/package-format-v1.md)、[Antigravity 插件](https://antigravity.google/docs/build-plugins/)。

## 许可证

本项目采用 [GNU 通用公共许可证第 3 版](LICENSE)（`GPL-3.0-only`）。
