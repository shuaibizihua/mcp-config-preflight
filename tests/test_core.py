"""Synthetic fixtures only. Do not read the user's MCP settings."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mcp_config_preflight.core import ConfigError, compare_configs


def records(servers, root="mcpServers"):
    return json.dumps({root: servers}).encode()


def codes(row):
    return {f["code"]: f["severity"] for f in row["findings"]}


class ConfigComparisonTests(unittest.TestCase):
    def test_same_stdio_three_formats(self):
        configs = {
            "codex": b'[mcp_servers."test.one"]\ncommand="python"\nargs=["-V"]\n',
            "vscode": records({"test.one": {"type": "stdio", "command": "python",
                                             "args": ["-V"]}}, "servers"),
            "claude": records({"test.one": {"command": "python", "args": ["-V"]}}),
        }
        for a, left in configs.items():
            for b, right in configs.items():
                with self.subTest(a=a, b=b):
                    self.assertEqual(compare_configs(left, right), {
                        "source": a, "target": b, "servers": [{
                            "index": 1, "source_index": 1, "target_index": 1,
                            "state": "unchanged", "findings": [],
                        }],
                    })

    def test_exact_names_and_original_ordinals(self):
        row = {"command": "python"}
        left = records({"first": row, "SECOND": row, "last": row})
        right = records({"last": row, "first": row, "second": row})
        out = compare_configs(left, right)["servers"]
        self.assertEqual(
            [(r["index"], r["source_index"], r["target_index"], r["state"]) for r in out],
            [(1, 1, 2, "unchanged"), (2, 2, None, "removed"),
             (3, 3, 1, "unchanged"), (4, None, 3, "added")],
        )
        self.assertEqual(codes(out[1]), {"server_removed": "error"})
        self.assertEqual(codes(out[3]), {"server_added": "info"})

    def test_whole_section_loss_requires_explicit_codex(self):
        left = b'[mcp_servers.tools]\nurl="https://example.invalid/mcp"'
        for target in (b"", b"# empty", b'model="example"'):
            with self.assertRaises(ConfigError):
                compare_configs(left, target)
            report = compare_configs(left, target, target_format="codex")
            self.assertEqual(codes(report["servers"][0]), {"server_removed": "error"})
        self.assertEqual(compare_configs(records({}), b"[mcp_servers]")["servers"], [])

    def test_url_and_auth_mapping(self):
        left = records({"web": {"type": "streamable-http", "url": "https://example.invalid",
                                "headers": {"X-Demo": "sample"}}})
        right = (b'[mcp_servers.web]\nurl="https://example.invalid"\n'
                 b'http_headers = { X-Demo = "sample" }')
        self.assertEqual(compare_configs(left, right)["servers"][0]["findings"], [])
        changed = (b'[mcp_servers.web]\nurl="https://second.invalid"\n'
                   b'env_http_headers = { X-Demo = "SAMPLE" }\n'
                   b'bearer_token_env_var="SAMPLE_TOKEN"')
        self.assertEqual(codes(compare_configs(left, changed)["servers"][0]), {
            "url_changed": "warning", "headers_changed": "warning",
        })

    def test_cross_client_interactive_input_loss(self):
        left = records({"demo": {"type": "stdio", "command": "python",
                                 "args": ["1", "2"], "envFile": ".env",
                                 "env": {"KEY": "${input:prompt}"}, "cwd": "${workspaceFolder}",
                                 "sandboxEnabled": True}}, "servers")
        right = b'[mcp_servers.demo]\ncommand="py"\nargs=["2","1"]\nenabled=false'
        result = compare_configs(left, right)["servers"][0]
        self.assertEqual(result["state"], "changed")
        self.assertEqual(set(codes(result)), {
            "disabled", "command_changed", "args_changed", "cwd_changed",
            "env_changed", "placeholder_review", "settings_review",
        })
        self.assertEqual(codes(compare_configs(right, left)["servers"][0])["enabled"], "info")

    def test_forwarded_variables_and_transport(self):
        local = (b'[mcp_servers.one]\ncommand="python"\n'
                 b'env_vars=["ONE",{name="TWO",source="remote"}]')
        moved = local.replace(b"remote", b"local")
        self.assertEqual(codes(compare_configs(local, moved)["servers"][0]), {"env_changed": "warning"})
        remote = records({"one": {"type": "ws", "url": "wss://example.invalid/mcp"}})
        entry = compare_configs(local, remote)["servers"][0]
        self.assertIn("transport_changed", codes(entry))
        self.assertNotIn("invalid_definition", codes(entry))
        sse = records({"one": {"type": "sse", "url": "https://example.invalid"}}, "servers")
        self.assertIn("transport_changed", codes(compare_configs(remote, sse)["servers"][0]))

    def test_bad_definitions_are_reported_individually(self):
        for server in (
            None, [], 3, {}, {"url": "https://example.invalid"}, {"command": ""},
            {"command": "python", "url": "https://example.invalid"},
            {"command": "python", "args": [0]}, {"command": "python", "env": {"x": 2}},
            {"command": "python", "enabled": "false"}, {"command": "python", "headers": {}},
            {"type": "stdio", "url": "x"}, {"type": ["http"], "url": "x"},
            {"type": "http", "url": "x", "headers": {"header": False}},
            {"type": "http", "url": "x", "cwd": "sample"}, {"type": "unknown", "url": "x"},
        ):
            target = records({"item": server, "healthy": {"command": "demo"}})
            rows = compare_configs(records({}), target)["servers"]
            self.assertEqual(codes(rows[0])["invalid_definition"], "error")
            self.assertNotIn("invalid_definition", codes(rows[1]))
            self.assertIn("source_invalid", codes(compare_configs(target, records({}))["servers"][0]))

    def test_editor_specific_fields(self):
        editor = {"type": "stdio", "command": "demo", "env": {"port": 42, "opt": None}}
        left = records({"item": editor}, "servers")
        self.assertEqual(codes(compare_configs(left, left)["servers"][0]), {})
        del editor["type"]
        omitted = records({"item": editor}, "servers")
        self.assertIn("invalid_definition", codes(compare_configs(left, omitted)["servers"][0]))

    def test_output_contains_no_dynamic_data(self):
        marker = "SYNTHETIC_MARKER"
        entry = {"type": "http", "url": "https://example.invalid/" + marker,
                 "headers": {marker: "Bearer ${SYNTHETIC_MARKER}"},
                 "headersHelper": marker, marker: {"extra": marker}}
        left = records({marker: entry})
        right = records({marker: dict(entry, headers={"X-Test": marker})})
        report = compare_configs(left, right)
        serialized = json.dumps(report)
        self.assertNotIn(marker, serialized)
        self.assertNotIn("example.invalid", serialized)
        self.assertEqual(codes(report["servers"][0]), {
            "headers_changed": "warning", "settings_review": "warning",
        })
        unchanged = compare_configs(left, left)["servers"][0]
        self.assertEqual(unchanged["state"], "unchanged")
        self.assertIn("placeholder_review", codes(unchanged))

    def test_commands_helpers_and_references_are_only_data(self):
        data = records({
            "remote": {"type": "http", "url": "https://example.invalid",
                       "headersHelper": "example-helper"},
            "local": {"command": "example-command", "env": {"A": "${SAMPLE_VAR}"}},
        })
        with (
            patch("builtins.open") as opening,
            patch("socket.socket") as networking,
            patch("subprocess.Popen") as process,
            patch("os.getenv") as environment,
            patch("os.system") as shell,
        ):
            rows = compare_configs(data, data)["servers"]
        for mock in (opening, networking, process, environment, shell):
            mock.assert_not_called()
        self.assertIn("settings_review", codes(rows[0]))
        self.assertIn("placeholder_review", codes(rows[1]))

    def test_broken_target_does_not_imply_reactivation(self):
        old = b'[mcp_servers.test]\ncommand="python"\nenabled=false'
        new = b'[mcp_servers.test]\nenabled=true'
        entry = compare_configs(old, new)["servers"][0]
        self.assertIn("invalid_definition", codes(entry))
        self.assertNotIn("enabled", codes(entry))

    def test_strict_syntax_and_private_errors(self):
        for data in (
            b'{"servers":{"PRIVATE":{},"PRIVATE":{}}}', b'{"servers":{},"mcpServers":{}}',
            b'{"mcpServers":{"PRIVATE":{"command":"x","command":"y"}}}',
            b'{"servers":{ "PRIVATE": NaN }}', b'{"servers":{ "PRIVATE": 1e1000 }}',
            b'{"servers":{ /* PRIVATE */ }}', b'{"servers":{},}', b'{"servers":[]}',
            b'{"mcp_servers":{}}', b'{"PRIVATE":"value"}', b'[mcpServers.PRIVATE]',
            b'[mcp_servers.PRIVATE]\ncommand = "foo"\ncommand = "bar"',
            b'[mcp_servers.PRIVATE', b'\xffPRIVATE', b'X' * (1024 * 1024 + 1),
            records({str(i): {} for i in range(1025)}),
        ):
            with self.assertRaises(ConfigError) as caught:
                compare_configs(data, records({}))
            self.assertNotIn("PRIVATE", str(caught.exception))
            self.assertIsNone(caught.exception.__context__)
        with self.assertRaises(ConfigError):
            compare_configs(records({}), records({}), source_format="vscode")
        with self.assertRaises(ConfigError):
            compare_configs(records({}), records({}), target_format="other")
        self.assertEqual(compare_configs(b"\xef\xbb\xbf" + records({}), records({}))["servers"], [])


if __name__ == "__main__":
    unittest.main()
