"""JSON-RPC framing for the MCP server."""

import json

from apikeys import access
from ledger import mcp
from ledger.plans import PlanError


def _ok(rid, result):
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def _err(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


READ_TOOLS = ("library_search", "work_get")


def _tools_call(user, params, key):
    name = str(params.get("name", ""))
    try:
        access.check(key, access.READ if name in READ_TOOLS else access.WRITE)
        data = mcp.call_tool(user, name, params.get("arguments") or {})
    except (PlanError, access.AccessError) as e:
        access.record(user, key, "mcp", name, ok=False, detail=str(e))
        return {"isError": True, "content": [{"type": "text", "text": str(e)}]}
    detail = json.dumps(params.get("arguments") or {})
    access.record(user, key, "mcp", name, ok=True, detail=detail)
    return {"content": [{"type": "text", "text": json.dumps(data)}]}


PROMPTS = {
    "log": (
        "Log something I watched, played or read",
        "what",
        (
            "Find this in my library with library_search and record it, asking if "
            "more than one title matches: {what}"
        ),
    ),
}


def _prompt(rid, params):
    entry = PROMPTS.get(params.get("name"))
    if not entry:
        return _err(rid, -32602, "Unknown prompt")
    description, argument, text = entry
    what = str((params.get("arguments") or {}).get(argument, ""))[:500]
    message = {
        "role": "user",
        "content": {"type": "text", "text": text.format(what=what)},
    }
    return _ok(rid, {"description": description, "messages": [message]})


def _prompt_list():
    return [
        {
            "name": name,
            "description": description,
            "arguments": [{"name": argument, "required": True}],
        }
        for name, (description, argument, _text) in PROMPTS.items()
    ]


def handle(user, message, key=None):  # noqa: PLR0911 - one return per method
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
                "capabilities": {"tools": {}, "prompts": {}},
                "serverInfo": {"name": "medialedger", "version": "1"},
            },
        )
    if method == "tools/list":
        tools = [{"name": n, **spec} for n, spec in mcp.TOOLS.items()]
        return _ok(rid, {"tools": tools})
    if method == "tools/call":
        return _ok(rid, _tools_call(user, message.get("params") or {}, key))
    if method == "prompts/list":
        return _ok(rid, {"prompts": _prompt_list()})
    if method == "prompts/get":
        return _prompt(rid, message.get("params") or {})
    if method == "ping":
        return _ok(rid, {})
    return _err(rid, -32601, f"Method not found: {method}")


def serve(user, lines, write, key=None):
    """Read one JSON message per line, write one reply per request."""
    for line in lines:
        if not line.strip():
            continue
        try:
            reply = handle(user, json.loads(line), key)
        except json.JSONDecodeError:
            reply = _err(None, -32700, "Parse error")
        if reply is not None:
            write(json.dumps(reply))
