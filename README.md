# MCP Config Preflight

English · [简体中文](README.zh-CN.md)

Compare two local MCP server configurations before switching clients or after an update. Find missing servers, changed launch arguments and settings that need a second look. Reports identify servers by position so you can discuss a change without pasting the configuration.

## Try the included examples

Use **Python 3.11 or newer**. Extract the [repository](https://github.com/shuaibizihua/mcp-config-preflight) and run the commands from its root folder. The script uses the Python standard library and requires no installation. Pass the original file first and the proposed or current file second.

```sh
python preflight.py examples/codex.toml examples/vscode.json
```

This comparison intentionally exits with code `1`. Open the [source](examples/codex.toml) and [target](examples/vscode.json) side by side to follow the results.

| Source → target | Example server | Result |
| --- | --- | --- |
| `#1 → #2` | `tools` | The target adds `--verbose` and changes `MODE` from a literal to `${env:DEMO_MODE}`. Check whether that variable is available at startup. |
| `#2 → #1` | `docs` | The supported settings match. Moving the entry alone is harmless to the comparison. |
| `#3 → -` | `archive` | Missing from the target. Check for a rename or accidental deletion. |

Names appear here only to explain the synthetic files. The tool matches exact, case-sensitive names in memory and numbers entries from 1 in each file's declaration order. Renaming a server produces a removal and an addition. Text reports omit unchanged rows without findings. Add `--json` to include every row with `source_index` and `target_index`. A missing position is `null` in JSON.

### Check for a missing section

```sh
python preflight.py examples/codex.toml examples/after-update.toml --target-format codex
```

The [updated file](examples/after-update.toml) contains no MCP section. Explicit Codex mode treats valid TOML without a recognized server section as an empty list. All three entries are reported as removed, with exit code `1`. Auto-detection instead returns `2` because the format is uncertain. Use this override only when you know which file you have. [Codex issue #36465](https://github.com/openai/codex/issues/36465) describes a user losing registrations. A comparison needs a previous copy and cannot recover lost settings.

### Check an equivalent migration

```sh
python preflight.py examples/codex.toml examples/claude.json
```

The [Claude Code example](examples/claude.json) preserves the three server definitions under the supported comparison rules. Expected exit code `0`.

## Supported input

| Format flag | Client reference | Top-level server map |
| --- | --- | --- |
| `codex` | [Codex config.toml](https://developers.openai.com/codex/mcp/) | `mcp_servers` in TOML |
| `vscode` | [VS Code mcp.json](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) | `servers` in JSON |
| `claude` | [Claude Code .mcp.json](https://code.claude.com/docs/en/mcp) | `mcpServers` in JSON |

`--source-format` and `--target-format` default to `auto`. Auto-detection requires exactly one recognized server map and matching syntax. Use **strict JSON**. For JSONC, prepare a separate copy without comments or trailing commas. Each file must use UTF-8, fit within 1 MiB and contain at most 1,024 servers. Duplicate keys are rejected.

The tool compares transport, command, ordered arguments, working directory, URL, environment settings, headers, selected authentication fields and enabled state. It checks basic definition consistency. Client-specific fields can trigger `settings_review`. An unchanged row can still carry a warning.

`placeholder_review` flags variable references such as `${VAR}` for manual review. Confirm that your target client supports the syntax and can access the variable at startup. [Claude Code issue #107981](https://github.com/anthropics/claude-code/issues/107981) describes a timing problem that static checks cannot establish. Top-level declarations such as VS Code `inputs` are outside the comparison.

## Automation

```sh
python preflight.py examples/codex.toml examples/claude.json --json --strict
```

| Exit code | Meaning |
| --- | --- |
| `0` | No blocking finding. Warnings are allowed by default. |
| `1` | A server disappeared or a target definition failed a check. With `--strict` any warning also blocks. |
| `2` | Argument, file access, size, parsing or format error. |

Use `--lang zh` for Chinese text or `--help` for all options. With `--json`, read the result from standard output. Input errors go to standard error.

## Privacy and limits

Use ordinary local files. The reader rejects symbolic links, Windows reparse points and explicit network shares. Keep inputs on a local disk, since mounted filesystems can appear local. The tool reads only the two supplied configurations. It never rewrites them, starts servers, expands variables, reads referenced environment files or contacts endpoints.

Reports omit server names, input paths, commands, URLs, argument values, headers and secrets. They still reveal client formats, counts, entry positions and categories of changes. Review output before sharing. Successful comparison does not guarantee that a client can start or connect to a server.

Run the test suite with `python -B -m unittest discover -s tests -v`. For [issue reports](https://github.com/shuaibizihua/mcp-config-preflight/issues), include the Python version and a minimal synthetic example. Keep real configurations private.

[MIT license](LICENSE)
