import contextlib
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from cueline_voice import VERSION, mcp

META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}


def request(identifier, method, **params):
    return {"jsonrpc": "2.0", "id": identifier, "method": method, "params": params}


class McpTests(unittest.TestCase):
    def exchange(self, *messages):
        with tempfile.TemporaryDirectory() as folder:
            run = subprocess.run(
                [sys.executable, "-c", "from cueline_voice import mcp; mcp.serve()"],
                input="".join(
                    (m if isinstance(m, str) else json.dumps(m)) + "\n" for m in messages
                ),
                capture_output=True,
                encoding="utf-8",
                timeout=30,
                check=True,
                cwd=pathlib.Path(__file__).parents[1],
                env=os.environ | {"CUELINE_VOICE_DATA": folder},
            )
        return [json.loads(line) for line in run.stdout.splitlines()]

    def test_initialize_handshake(self):
        initialize, listed, called, ping = self.exchange(
            request(1, "initialize", protocolVersion="2025-06-18", capabilities={}),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            request(2, "tools/list"),
            request(3, "tools/call", name="check_computer", arguments={"characters": 100}),
            request(4, "ping"),
        )
        self.assertEqual("2025-06-18", initialize["result"]["protocolVersion"])
        self.assertEqual(
            {"name": "cueline-voice", "version": VERSION}, initialize["result"]["serverInfo"]
        )
        self.assertEqual(["check_computer"], [tool["name"] for tool in listed["result"]["tools"]])
        self.assertEqual(6, called["result"]["structuredContent"]["speechSeconds"])
        self.assertEqual({}, ping["result"])

    def test_per_request_version(self):
        discover, listed, old, incomplete = self.exchange(
            request(1, "server/discover", _meta=META),
            request(2, "tools/list", _meta=META),
            request(
                3,
                "tools/list",
                _meta=META | {"io.modelcontextprotocol/protocolVersion": "1900-01-01"},
            ),
            request(
                4, "tools/list", _meta={"io.modelcontextprotocol/protocolVersion": "2026-07-28"}
            ),
        )
        self.assertEqual(["2026-07-28"], discover["result"]["supportedVersions"])
        self.assertEqual("complete", listed["result"]["resultType"])
        self.assertEqual(-32022, old["error"]["code"])
        self.assertEqual(-32602, incomplete["error"]["code"])

    def test_errors(self):
        broken, method, tool, text = self.exchange(
            "{not json",
            request(1, "resources/list"),
            request(2, "tools/call", name="other"),
            request(3, "tools/call", name="check_computer", arguments={"text": "private words"}),
        )
        self.assertEqual(
            [-32700, -32601, -32602], [r["error"]["code"] for r in (broken, method, tool)]
        )
        self.assertTrue(text["result"]["isError"])
        self.assertNotIn("private words", json.dumps(text))

    def test_error_inside_the_check_does_not_blame_the_request(self):
        call = json.dumps(request(1, "tools/call", name="check_computer")).encode()
        with (
            mock.patch.object(mcp.check, "read_hardware", side_effect=ValueError),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(-32603, mcp.handle(call)["error"]["code"])


if __name__ == "__main__":
    unittest.main()
