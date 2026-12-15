"""Command line interface. Nothing in the output is free text from either input."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys

from . import __version__
from .core import MAX_BYTES, ConfigError, compare_configs

FORMATS = ("auto", "codex", "vscode", "claude")
MESSAGES = {
    "server_added": ("New server in target.", "目标中新增了服务。"),
    "server_removed": ("Server missing from target. Check for a rename or accidental loss.", "目标缺少服务，请核对是否改名或遗漏。"),
    "enabled": ("Server was enabled.", "服务已启用。"),
    "disabled": ("Server is disabled in target.", "服务在目标中被禁用。"),
    "source_invalid": ("Review the source definition before comparing.", "请先检查来源中的服务定义。"),
    "invalid_definition": ("Check target transport, command or URL and field types.", "请检查目标的传输方式、命令或 URL 及字段类型。"),
    "transport_changed": ("Transport changed. Check client support.", "传输方式变化，请确认客户端支持。"),
    "command_changed": ("Launch command changed.", "启动命令发生变化。"),
    "args_changed": ("Command arguments or their order changed.", "命令参数或参数顺序发生变化。"),
    "url_changed": ("Endpoint changed. Review locally before connecting.", "服务地址变化，连接前请在本地核对。"),
    "cwd_changed": ("Working directory changed.", "工作目录发生变化。"),
    "env_changed": ("Environment settings changed. Verify required variables locally.", "环境设置变化，请在本地核对必要变量。"),
    "headers_changed": ("Request header or authentication settings changed.", "请求头或身份验证设置发生变化。"),
    "placeholder_review": ("Review variable syntax and availability at startup.", "请确认占位符语法及变量在启动时是否可用。"),
    "settings_review": ("Review fields beyond the supported comparison.", "部分字段超出比对范围，请手动检查。"),
}
STATES = {"added": "新增", "removed": "缺失", "changed": "变化", "unchanged": "未变"}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes unrecognized inputs, including local paths.
        self.exit(2, "Invalid arguments. Use --help to see supported options.\n")


def read_local(filename):
    """Read at most one MiB. Reject explicit shares, linked paths and special files."""
    if not filename or filename.startswith(("//", "\\\\")):
        raise ConfigError("regular file required")
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        if ":" in os.path.splitdrive(filename)[1] or (Path(filename).drive and not Path(filename).is_absolute()):
            raise ConfigError("regular file required")
        get_type = ctypes.windll.kernel32.GetDriveTypeW
        get_type.argtypes = [wintypes.LPCWSTR]
        get_type.restype = wintypes.UINT
        if get_type(Path(filename).absolute().anchor) not in (2, 3, 6):
            raise ConfigError("local file required")
    path = Path(filename).absolute()
    for entry in [*reversed(path.parents), path]:
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ConfigError("regular file required")
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
        raise ConfigError("regular file required")
    with path.open("rb") as source:
        data = source.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ConfigError("file too large")
    return data


def render(result, zh):
    def t(en, cn):
        return cn if zh else en

    def pos(index):
        return "-" if index is None else f"#{index}"

    rows = result["servers"]
    counts = {state: sum(row["state"] == state for row in rows) for state in STATES}
    print("MCP Config Preflight  |  " + result["source"] + " -> " + result["target"])
    print("  ".join(f"{t(s, STATES[s])} {n}" for s, n in counts.items()))
    print(t("Positions count servers in declaration order. A dash means absent.",
            "序号按两份配置各自的服务声明顺序计算，短横线表示缺失。"))
    for row in rows:
        if row["state"] == "unchanged" and not row["findings"]:
            continue
        state = row["state"]
        print(f"\n{pos(row['source_index'])} -> {pos(row['target_index'])}  {t(state, STATES[state])}")
        for item in row["findings"]:
            code = item["code"]
            print(f"  [{item['severity']}] {code}  {t(*MESSAGES[code])}")
    if not rows:
        print(t("Both server lists are empty.", "两份配置的服务列表都为空。"))
    print(t("\nStatic comparison only. No servers were started.", "\n仅做静态比对，未启动任何服务。"))


def main(argv=None):
    parser = Parser(prog="mcp-preflight", allow_abbrev=False,
                    description="Compare two local MCP server lists. No commands are run.")
    parser.add_argument("source", help="Original configuration or backup")
    parser.add_argument("target", help="Proposed or current configuration")
    parser.add_argument("--source-format", choices=FORMATS, default="auto")
    parser.add_argument("--target-format", choices=FORMATS, default="auto")
    parser.add_argument("--json", action="store_true", help="Emit a redacted machine-readable result")
    parser.add_argument("--lang", choices=("en", "zh"), default="en", help="Text report language")
    parser.add_argument("--strict", action="store_true", help="Exit 1 for warnings as well as errors")
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    args = parser.parse_args(argv)
    zh = args.lang == "zh"
    if zh:
        # Windows' legacy ANSI code page can corrupt Chinese when piped to a file.
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure") and not stream.isatty():
                stream.reconfigure(encoding="utf-8")
    files = []
    for role in ("source", "target"):
        try:
            files.append(read_local(getattr(args, role)))
        except (OSError, ValueError, OverflowError, RecursionError):
            msg = "请选择不超过 1 MiB 的本地常规文件。" if zh else "Use a regular local file up to 1 MiB."
            print(f"{role}: {msg}", file=sys.stderr)
            return 2
    try:
        result = compare_configs(*files, args.source_format, args.target_format)
    except ConfigError as exc:
        print("无法解析配置，请检查格式、编码、重复键和服务列表。" if zh else str(exc), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=True, indent=2))
    else:
        render(result, zh)
    block = {"warning", "error"} if args.strict else {"error"}
    return int(any(f["severity"] in block for row in result["servers"] for f in row["findings"]))
