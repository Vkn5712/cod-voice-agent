"""Gives Claude Code the agent's own tools during a test call, over MCP, and sends each use to the real tool server.

The request is filled in the way Bolna does it: from the same `param` template, with the call's own id put in by the
platform. Usage: python -m codagent.mcp <server url> <secret> <call id>
"""
import json
import sys
import urllib.request

from .agent import TOOLS, request


def send(url: str, secret: str, call_id: str, name: str, args: dict) -> str:
    r = request(next(t for t in TOOLS if t["name"] == name), url, secret)
    filled = {key: template % {**args, "execution_id": call_id} for key, template in r["param"].items()}
    ask = urllib.request.Request(r["url"], json.dumps(filled).encode(), {"Content-Type": "application/json", "Authorization": r["api_token"]})
    with urllib.request.urlopen(ask, timeout=10) as answer:
        return answer.read().decode()


def main(url, secret, call_id):
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        m = json.loads(line)
        if "id" not in m:
            continue
        if m["method"] == "initialize":
            result = {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {"tools": {}}, "serverInfo": {"name": "shop", "version": "1"}}
        elif m["method"] == "tools/list":
            result = {"tools": [{"name": t["name"], "description": t["description"], "inputSchema": t["parameters"]} for t in TOOLS]}
        elif m["method"] == "tools/call":
            try:
                text, bad = send(url, secret, call_id, m["params"]["name"], m["params"].get("arguments") or {}), False
            except Exception as e:                      # the agent has to hear about a failure, as it would on a call
                text, bad = f"the shop's system did not answer: {type(e).__name__}", True
            result = {"content": [{"type": "text", "text": text}], "isError": bad}
        else:
            result = {}
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": result}), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
