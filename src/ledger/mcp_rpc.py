"""JSON-RPC framing for the MCP server."""

import json

from ledger import mcp
from ledger.plans import PlanError


def _ok(rid, result):
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def _err(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _tools_call(user, params):
    try:
        data = mcp.call_tool(
            user, params.get("name", ""), params.get("arguments") or {}
        )
    except PlanError as e:
        return {"isError": True, "content": [{"type": "text", "text": str(e)}]}
    return {"content": [{"type": "text", "text": json.dumps(data)}]}


def handle(user, message):
    """Answer one decoded JSON-RPC message; None for notifications."""
    method = message.get("method", "")
    rid = message.get("id")
    if rid is None:
        return None
    if method == "initialize":
        return _ok(
            rid,
            {
                "protocolVersion": mcp.PROTOCOL,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "medialedger", "version": "1"},
            },
        )
    if method == "tools/list":
        tools = [{"name": n, **spec} for n, spec in mcp.TOOLS.items()]
        return _ok(rid, {"tools": tools})
    if method == "tools/call":
        return _ok(rid, _tools_call(user, message.get("params") or {}))
    if method == "ping":
        return _ok(rid, {})
    return _err(rid, -32601, f"Method not found: {method}")


def serve(user, lines, write):
    """Read one JSON message per line, write one reply per request."""
    for line in lines:
        if not line.strip():
            continue
        try:
            reply = handle(user, json.loads(line))
        except json.JSONDecodeError:
            reply = _err(None, -32700, "Parse error")
        if reply is not None:
            write(json.dumps(reply))
