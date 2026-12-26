"""MCP server over stdio with one tool, for both protocol generations in use."""

import json
import sys
from typing import Any

from cueline_voice import VERSION, check

MODERN = "2026-07-28"  # the version comes with every request
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")  # agreed once, in initialize
SERVER = {"name": "cueline-voice", "version": VERSION}
CACHE = {"ttlMs": 3600000, "cacheScope": "public"}
TOOL = {
    "name": "check_computer",
    "description": "Check whether this computer can run Cueline Voice "
    "and how long a text of a given length takes. "
    "Pass the number of characters, never the text itself.",
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {"characters": {"type": "integer", "minimum": 1, "maximum": 1000000}},
    },
}


class McpError(Exception):
    """An error in the form that the protocol wants."""

    def __init__(self, code: int, message: str, **data: object) -> None:
        super().__init__(message)
        self.body = {"code": code, "message": message} | ({"data": data} if data else {})


def serve() -> None:
    """Answer requests from stdin until it closes. Only the protocol goes to stdout."""
    for line in sys.stdin.buffer:
        if line.strip() and (response := handle(line)):
            print(json.dumps(response), flush=True)


def handle(line: bytes) -> dict[str, Any] | None:
    """Return the response to one message; None for notifications."""
    response: dict[str, Any] = {"jsonrpc": "2.0", "id": None}
    try:
        try:
            message = json.loads(line)
        except ValueError:
            raise McpError(-32700, "Parse error") from None
        if not isinstance(message, dict) or not isinstance(message.get("method"), str):
            raise McpError(-32600, "Invalid request")
        if "id" not in message:
            return None
        response["id"] = message["id"]
        params = message.get("params", {})
        if not isinstance(params, dict) or not isinstance(params.get("_meta", {}), dict):
            raise McpError(-32602, "Invalid params")
        response["result"] = _result(message["method"], params)
    except McpError as error:
        response["error"] = error.body
    except Exception as error:  # noqa: BLE001 - one bad request must not end the server
        print(f"MCP request failed: {type(error).__name__}", file=sys.stderr)
        response["error"] = {"code": -32603, "message": "Internal error"}
    return response


def _result(method: str, params: dict[str, Any]) -> dict[str, Any]:
    meta = params.get("_meta", {})
    version = meta.get("io.modelcontextprotocol/protocolVersion")
    if version is None:
        return _legacy_result(method, params)
    if version != MODERN:
        raise McpError(
            -32022, "Unsupported protocol version", supported=[MODERN], requested=version
        )
    if "io.modelcontextprotocol/clientCapabilities" not in meta:
        raise McpError(-32602, "Missing clientCapabilities")
    if method == "server/discover":
        result: dict[str, Any] = {
            "supportedVersions": [MODERN],
            "capabilities": {"tools": {}},
        } | CACHE
    elif method == "tools/list":
        result = {"tools": [TOOL]} | CACHE
    else:
        result = _call_tool(method, params)
    return result | {
        "resultType": "complete",
        "_meta": {"io.modelcontextprotocol/serverInfo": SERVER},
    }


def _legacy_result(method: str, params: dict[str, Any]) -> dict[str, Any]:
    if method == "initialize":
        requested = params.get("protocolVersion")
        return {
            "protocolVersion": requested if requested in LEGACY else LEGACY[0],
            "capabilities": {"tools": {}},
            "serverInfo": SERVER,
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    return _call_tool(method, params)


def _call_tool(method: str, params: dict[str, Any]) -> dict[str, Any]:
    if method != "tools/call":
        raise McpError(-32601, "Method not found")
    if params.get("name") != TOOL["name"]:
        raise McpError(-32602, "Unknown tool")
    arguments = params.get("arguments") or {}
    try:
        if not isinstance(arguments, dict) or set(arguments) - {"characters"}:
            raise check.CharactersError("The only argument is 'characters'.")
        result = check.check(**arguments)
    except check.CharactersError as error:
        return {"content": [{"type": "text", "text": str(error)}], "isError": True}
    return {
        "content": [{"type": "text", "text": json.dumps(result)}],
        "structuredContent": result,
        "isError": False,
    }
