"""AGROVERSE-aware Codex statusline provider over newline-delimited MCP."""

import json
import sys


URI = "ui://agroverse-statusline/footer"
TOOL = {
    "name": "statusline",
    "title": "AGROVERSE statusline",
    "description": "Show the current model, agent state, context usage, and workspace.",
    "inputSchema": {"type": "object", "properties": {}},
    "_meta": {
        "openai/ui": {"entrypoints": [{"type": "statusline", "resourceUri": URI}]}
    },
}


def render(state):
    thread = state.get("thread", {}) if isinstance(state, dict) else {}
    model = thread.get("model", {}).get("display_name") or "Codex"
    agent = thread.get("agent", {})
    agent_state = agent.get("state")
    workspace = thread.get("workspace", {})
    cwd = workspace.get("cwd") or "AGROVERSE"
    usage = thread.get("usage", {})
    used = usage.get("context", {}).get("used_percentage")

    children = [
        {"type": "text", "props": {"color": "status-model"}, "children": [model]},
        {"type": "text", "children": ["AGROVERSE"]},
    ]
    if agent_state:
        children.append({"type": "italic", "children": [str(agent_state)]})
    if isinstance(used, (int, float)):
        children.append({"type": "text", "children": [f"ctx {used:.0f}%"]})
    if cwd:
        children.append({"type": "text", "props": {"color": "text-muted"}, "children": [str(cwd)]})
    return {"type": "row", "props": {"gap": 1, "wrap": "wrap"}, "children": children}


def respond(method, params):
    if method == "initialize":
        return {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": {"name": "agroverse-statusline", "version": "1.0"},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        if params.get("name") != TOOL["name"]:
            raise ValueError("Unknown tool name")
        return {"content": [{"type": "text", "text": f"The statusline resource is {URI}."}]}
    if method == "resources/list":
        return {"resources": [{"name": "footer", "uri": URI, "mimeType": "application/json"}]}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read":
        if params.get("uri") != URI:
            raise ValueError("Unknown resource URI")
        state = params.get("_meta", {}).get("com.openai/codex-statusline-state", {})
        return {
            "contents": [
                {"uri": URI, "mimeType": "application/json", "text": json.dumps(render(state), ensure_ascii=False)}
            ]
        }
    raise KeyError(method)


def main():
    for line in sys.stdin.buffer:
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or not isinstance(request.get("method"), str):
                reply["error"] = {"code": -32600, "message": "Invalid request"}
            elif "id" not in request:
                continue
            else:
                reply["id"] = request["id"]
                reply["result"] = respond(request["method"], request.get("params", {}))
        except json.JSONDecodeError:
            reply["error"] = {"code": -32700, "message": "Parse error"}
        except KeyError:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        except (TypeError, ValueError, AttributeError):
            reply["error"] = {"code": -32602, "message": "Invalid parameters"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
