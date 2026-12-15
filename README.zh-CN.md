# MCP Config Preflight

[English](README.md) · 简体中文

切换客户端前或软件更新后，可以用这个工具比对两份本地 MCP 配置，找出遗漏的服务、改动过的启动参数和需要手动核对的设置。报告用序号标识服务，讨论问题时无需贴出原始配置。

## 先试一次迁移

需要 **Python 3.11 或更高版本**。完整解压[项目](https://github.com/shuaibizihua/mcp-config-preflight)，在项目根目录运行。脚本只用 Python 标准库，无需安装依赖。第一个参数填写原始配置或备份，第二个参数填写新配置或当前配置。

```sh
python preflight.py examples/codex.toml examples/vscode.json --lang zh
```

这组模拟数据故意漏掉了一个服务，预期退出码为 `1`。对照[来源文件](examples/codex.toml)和[目标文件](examples/vscode.json)即可定位变化。

| 来源 → 目标 | 示例中的服务名 | 结果 |
| --- | --- | --- |
| `#1 → #2` | `tools` | 目标新增了 `--verbose` 参数，`MODE` 从固定值改为 `${env:DEMO_MODE}`。请核对该变量在启动时是否可用。 |
| `#2 → #1` | `docs` | 比对范围内的设置相同。只移动声明位置不会判为变化。 |
| `#3 → -` | `archive` | 目标中缺少该项，请核对是否改名或误删。 |

上表为了讲解示例列出了模拟服务名，实际报告只显示序号。工具在内存中按区分大小写的完整名称匹配，两份文件各自按声明顺序从 1 开始编号。改名会显示为一项缺失和一项新增。文本报告省略没有提示的未变项。加上 `--json` 可查看所有服务的 `source_index` 和 `target_index`，缺失的位置用 `null` 表示。

### 检查更新后整个 MCP 配置段是否消失

```sh
python preflight.py examples/codex.toml examples/after-update.toml --target-format codex --lang zh
```

[更新后的示例](examples/after-update.toml)没有 MCP 配置段。明确指定 Codex 格式时，工具会把语法有效且没有已识别服务配置段的 TOML 当作空列表。此例会报告三个服务全部缺失，退出码为 `1`。自动识别模式无法确认格式，会返回 `2`。请只在了解文件来源时手动指定格式。[Codex 问题 #36465](https://github.com/openai/codex/issues/36465) 记录了服务注册信息丢失的情况。比对需要事先留存的副本，工具无法恢复丢失的设置。

### 核对保留了所有服务的迁移

```sh
python preflight.py examples/codex.toml examples/claude.json --lang zh
```

在工具支持的比对范围内，[Claude Code 示例](examples/claude.json)保留了三个服务的定义，预期退出码为 `0`。

## 支持的输入

| 格式选项 | 客户端文档 | 顶层服务表 |
| --- | --- | --- |
| `codex` | [Codex config.toml](https://developers.openai.com/codex/mcp/) | TOML 中的 `mcp_servers` |
| `vscode` | [VS Code mcp.json](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) | JSON 中的 `servers` |
| `claude` | [Claude Code .mcp.json](https://code.claude.com/docs/en/mcp) | JSON 中的 `mcpServers` |

`--source-format` 和 `--target-format` 默认都是 `auto`。自动识别要求文件中恰好存在一个受支持的服务表，且语法与格式相符。JSON 文件必须使用**严格 JSON**。如果原文件是 JSONC，请在副本中移除注释和尾随逗号。每份文件使用 UTF-8 编码，最大 1 MiB，最多 1,024 个服务，不允许重复键。

工具会比对传输方式、命令、参数及顺序、工作目录、URL、环境设置、请求头、部分认证字段和启用状态，并对定义做基本检查。客户端特有字段可能触发 `settings_review`。即使某项未变，也可能需要复核。

遇到 `placeholder_review` 时，请核对 `${VAR}` 等占位符是否符合目标客户端的语法，以及变量在启动时是否已经可用。[Claude Code 问题 #107981](https://github.com/anthropics/claude-code/issues/107981) 记录了变量展开时机引起的启动故障，静态比对无法判断实际的加载时机。VS Code 的顶层 `inputs` 等声明不在检查范围内。

## 自动化检查

```sh
python preflight.py examples/codex.toml examples/claude.json --json --strict
```

| 退出码 | 含义 |
| --- | --- |
| `0` | 没有阻止通过的问题。默认允许警告。 |
| `1` | 服务缺失或目标定义未通过检查。加上 `--strict` 后，任何警告也会触发此退出码。 |
| `2` | 参数、文件访问、大小、语法或格式有问题。 |

使用 `--lang zh` 查看中文文本报告，`--help` 查看全部参数。使用 `--json` 时，从标准输出读取比对结果。输入错误会写入标准错误流。

## 隐私与限制

请使用本地常规文件。工具拒绝符号链接、Windows 重解析点和显式网络共享路径。部分网络挂载看起来与本地磁盘相同，请自行确认文件位置。工具只读取指定的两份配置，不改写文件、不启动服务、不展开变量、不读取配置引用的环境文件，也不连接服务地址。

报告省略真实服务名、输入路径、命令、URL、参数值、请求头内容和密钥，但会显示客户端格式、服务数量、声明位置和变化类别。分享前请复核。比对通过不能保证客户端实际可以启动或连接服务。

在项目根目录运行 `python -B -m unittest discover -s tests -v` 执行测试。提交 [Issue](https://github.com/shuaibizihua/mcp-config-preflight/issues) 时，请附上 Python 版本和最小模拟示例，真实配置留在本地。

[MIT 许可证](LICENSE)
