"""An MCP client for the DeepFind connector, over stdio: the same protocol a researcher's AI uses.

  python3 connector/df.py tools
  python3 connector/df.py search "a question" [--scope records|build|all] [--limit 8]
  python3 connector/df.py get DF000000024348
  python3 connector/df.py deposit deposit.json        (a JSON object of deepfind_deposit's arguments)
  python3 connector/df.py deposits

The environment (DEEPFIND_STORE, DEEPFIND_FORMAT, DEEPFIND_BUILD, DEEPFIND_DEPOSITS) is passed to the server.
"""
import argparse
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "deepfind_mcp.py")


async def call(tool, args):
    params = StdioServerParameters(command=sys.executable, args=["-I", SERVER], env=dict(os.environ))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            if tool is None:
                return [{"name": t.name, "description": t.description.split("\n")[0]} for t in (await s.list_tools()).tools]
            res = await s.call_tool(tool, args)
            if getattr(res, "is_error", False):
                return {"error": [c.text for c in res.content]}
            sc = getattr(res, "structured_content", None)
            if sc:
                return sc.get("result", sc)
            return json.loads(res.content[0].text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["tools", "search", "get", "deposit", "deposits"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--scope", default="records")
    ap.add_argument("--limit", type=int, default=8)
    a = ap.parse_args()
    if a.cmd == "tools":
        out = asyncio.run(call(None, None))
    elif a.cmd == "search":
        out = asyncio.run(call("deepfind_search", {"question": a.arg, "scope": a.scope, "limit": a.limit}))
    elif a.cmd == "get":
        out = asyncio.run(call("deepfind_get_record", {"record_id": a.arg}))
    elif a.cmd == "deposit":
        out = asyncio.run(call("deepfind_deposit", json.load(open(a.arg))))
    else:
        out = asyncio.run(call("deepfind_list_deposits", {"limit": a.limit}))
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
