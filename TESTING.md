# 插件版测试记录

在 Windows 和 Python 3.12 环境运行 `python -m unittest discover -s tests -v`。全部使用虚构任务和临时配置。测试范围包括本地规则、模板防护、模拟 CLI、本机回环 API、父子会话过滤、重复触发、并发改名保护以及已打包 Hook 的标准输入输出。

| 客户端 | 实测范围 | 仍未验证 |
| --- | --- | --- |
| Codex | 在独立 CODEX_HOME 添加本地市场，安装、移除、重装，hooks/list 识别 UserPromptSubmit。直接调用安装缓存中的入口两次，通过真实 app-server 在隔离会话回读“星海-优化地图缩放交互” | 隔离环境中新定义待信任，没有声称桌面新会话已自动触发 |
| WorkBuddy | 模拟事件执行插件脚本，核对 systemMessage 和本地候选 | 客户端安装、展示和侧栏改名 |
| ZCode | 模拟事件执行插件脚本，核对 hookSpecificOutput 与本地候选 | 客户端安装、展示和侧栏改名 |
| MiniMax | 桌面清单与市场文件通过官方 V1 JSON Schema。CLI 用模拟输入测试。当前 CLI 构建提示不提供插件市场 | 桌面导入、CLI 市场安装和侧栏改名 |
| Antigravity | 单独验证。此轮四端回归不运行该客户端 | 不在本轮验收范围 |

不同客户端对第三方市场、Hook 权限和输出格式的支持可能不同。单元测试、清单校验和真实 UI 验收分别记录，不互相替代。
