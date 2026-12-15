"""Read-only MCP comparison. No file, process, network or environment access."""

import json
import math
import tomllib


class ConfigError(ValueError):
    """An input cannot be safely interpreted. Messages contain no input data."""


MAX_BYTES = 1024 * 1024
MAX_SERVERS = 1024
_ROOT = {"codex": "mcp_servers", "claude": "mcpServers", "vscode": "servers"}
_COMMON = {"command", "args", "env", "url"}
_FIELDS = {
    "codex": _COMMON | {"cwd", "enabled", "env_vars", "http_headers",
                        "env_http_headers", "bearer_token_env_var"},
    "vscode": _COMMON | {"type", "cwd", "envFile", "headers"},
    "claude": _COMMON | {"type", "headers"},
}
_ABSENT = object()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _finite(text):
    number = float(text)
    if not math.isfinite(number):
        raise ValueError
    return number


def _parse(raw, requested):
    if type(raw) is not bytes or len(raw) > MAX_BYTES:
        raise ConfigError("Expected at most 1 MiB of UTF-8 configuration data.")
    if type(requested) is not str or requested not in ("auto", *_ROOT):
        raise ConfigError("Unsupported configuration format.")
    try:
        text = raw.decode("utf-8-sig")
        is_json = requested in ("vscode", "claude") or (
            requested == "auto" and text.lstrip().startswith("{")
        )
        if is_json:
            data = json.loads(text, object_pairs_hook=_unique_object,
                              parse_constant=_finite, parse_float=_finite)
        else:
            data = tomllib.loads(text)
    except (ValueError, OverflowError, RecursionError):
        # Parser exceptions can contain arbitrary source fragments. Discard
        # their context before raising even a fixed, user-facing error.
        pass
    else:
        if not isinstance(data, dict):
            raise ConfigError("Expected a configuration object.")
        roots = [fmt for fmt, key in _ROOT.items() if key in data]
        # Explicit Codex mode permits a valid file whose entire MCP section
        # disappeared. Never infer this from a file of unknown provenance.
        if not roots and requested == "codex":
            return "codex", {}
        if len(roots) != 1 or requested not in ("auto", roots[0]):
            raise ConfigError("Expected exactly one matching MCP server section.")
        fmt = roots[0]
        if is_json != (fmt in ("vscode", "claude")):
            raise ConfigError("Server section does not match the file syntax.")
        servers = data[_ROOT[fmt]]
        if not isinstance(servers, dict) or len(servers) > MAX_SERVERS:
            raise ConfigError("Expected a map with at most 1024 MCP servers.")
        return fmt, servers
    raise ConfigError("Invalid configuration. Check UTF-8, syntax and duplicate keys.")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _mapping(value, *, vscode_env=False):
    return isinstance(value, dict) and all(
        _text(k) and (isinstance(v, str) or
                      (vscode_env and type(v) in (int, float, type(None))))
        for k, v in value.items()
    )


def _forwarded(values):
    return isinstance(values, list) and all(
        _text(v) or (isinstance(v, dict) and _text(v.get("name"))
                     and v.get("source", "local") in ("local", "remote"))
        for v in values
    )


def _transport(row, fmt):
    if fmt == "codex":
        return "stdio" if "command" in row else "http"
    value = row.get("type", "stdio" if fmt == "claude" else None)
    if fmt == "claude" and value == "streamable-http":
        return "http"
    return value


def _valid(row, fmt):
    if not isinstance(row, dict) or ("command" in row) == ("url" in row):
        return False
    if type(row.get("enabled", True)) is not bool or type(row.get("disabled", False)) is not bool:
        return False
    if "enabled" in row and "disabled" in row and row["enabled"] == row["disabled"]:
        return False
    transport = _transport(row, fmt)
    if fmt == "codex" and "type" in row and row["type"] != transport:
        return False
    if transport == "stdio":
        return (
            _text(row.get("command"))
            and isinstance(row.get("args", []), list)
            and all(isinstance(arg, str) for arg in row.get("args", []))
            and _mapping(row.get("env", {}), vscode_env=fmt == "vscode")
            and _forwarded(row.get("env_vars", []))
            and all(_text(row[k]) for k in ("cwd", "envFile") if k in row)
            and not row.keys() & {"headers", "http_headers", "env_http_headers",
                                  "bearer_token_env_var", "http_headers_helper", "headersHelper"}
        )
    return (
        (transport in ("http", "sse") or (fmt == "claude" and transport == "ws"))
        and _text(row.get("url"))
        and not row.keys() & {"command", "args", "cwd", "env", "env_vars", "envFile"}
        and all(_mapping(row[k]) for k in ("headers", "http_headers", "env_http_headers") if k in row)
        and ("bearer_token_env_var" not in row or _text(row["bearer_token_env_var"]))
    )


def _has_reference(row):
    # Inspect literal strings only. Never look up variables or call helpers.
    stack = [row]
    while stack:
        item = stack.pop()
        if isinstance(item, str) and "${" in item:
            return True
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


def _fields(row, fmt):
    """Normalize role-equivalent fields, retaining values only in memory."""
    return {
        "transport_changed": _transport(row, fmt),
        "command_changed": row.get("command"),
        "args_changed": row.get("args", []),
        "url_changed": row.get("url"),
        "cwd_changed": row.get("cwd"),
        "env_changed": (row.get("env", {}), row.get("env_vars", []), row.get("envFile")),
        "headers_changed": (
            row.get("http_headers" if fmt == "codex" else "headers", {}),
            row.get("env_http_headers", {}), row.get("bearer_token_env_var"),
            row.get("http_headers_helper"), row.get("headersHelper"),
        ),
    }


def _off(row):
    return row.get("enabled") is False or row.get("disabled") is True


def _compare_server(old, new, src, dst, valid_name):
    findings = []

    def report(code, severity="warning"):
        findings.append({"code": code, "severity": severity})

    source_valid = valid_name and _valid(old, src)
    target_valid = valid_name and _valid(new, dst)
    if old is not _ABSENT and not source_valid:
        report("source_invalid")
    if new is _ABSENT:
        report("server_removed", "error")
        return "removed", findings
    if old is _ABSENT:
        report("server_added", "info")
    if not target_valid:
        report("invalid_definition", "error")
    before = old if isinstance(old, dict) else {}
    after = new if isinstance(new, dict) else {}
    if target_valid and _off(after) and not _off(before):
        report("disabled")
    elif source_valid and target_valid and _off(before) and not _off(after):
        report("enabled", "info")

    changed = _off(before) != _off(after)
    if old is not _ABSENT:
        original = _fields(before, src)
        for code, value in _fields(after, dst).items():
            if original[code] != value:
                changed = True
                report(code)
    if _has_reference(after) or (src != dst and _has_reference(before)):
        report("placeholder_review")
    extra_before = before.keys() - _FIELDS[src]
    extra_after = after.keys() - _FIELDS[dst]
    if extra_before or extra_after:
        report("settings_review")
        if extra_before != extra_after or any(before[k] != after[k] for k in extra_before):
            changed = True
    if old is _ABSENT:
        return "added", findings
    # Findings about an unchanged, malformed or unverified entry still matter.
    if not (source_valid and target_valid):
        changed = changed or old != new or source_valid != target_valid
    return ("changed" if changed else "unchanged"), findings


def compare_configs(source: bytes, target: bytes, source_format: str = "auto",
                    target_format: str = "auto") -> dict:
    """Compare by exact name, returning only ordinals and fixed vocabulary."""
    src, left = _parse(source, source_format)
    dst, right = _parse(target, target_format)
    source_index = {name: i for i, name in enumerate(left, 1)}
    target_index = {name: i for i, name in enumerate(right, 1)}
    servers = []
    try:
        for i, name in enumerate(source_index | target_index, 1):
            state, findings = _compare_server(
                left.get(name, _ABSENT), right.get(name, _ABSENT), src, dst, _text(name)
            )
            servers.append({
                "index": i, "source_index": source_index.get(name),
                "target_index": target_index.get(name), "state": state, "findings": findings,
            })
    except RecursionError:
        pass
    else:
        return {"source": src, "target": dst, "servers": servers}
    raise ConfigError("Configuration is too deeply nested.")
