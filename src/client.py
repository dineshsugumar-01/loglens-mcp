"""Minimal Python SDK host/client that launches LogLens MCP over stdio."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER_PATH = Path(__file__).resolve().parent / "server.py"
DEFAULT_TIMEOUT = 15.0


def _extract_payload(result: Any) -> dict[str, Any]:
    """Read structured JSON payload returned by an MCP tool call."""
    if getattr(result, "structured_content", None) is not None:
        return result.structured_content
    if result.content and hasattr(result.content[0], "text"):
        return json.loads(result.content[0].text)
    raise RuntimeError("Tool returned an empty response.")


async def run_client(
    root: Path,
    log_path: str,
    level: str,
    query: str,
    context_lines: int,
    list_only: bool,
) -> int:
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER_PATH), "--root", str(root.resolve())],
    )

    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        init = await session.initialize()
        tools_resp = await session.list_tools()
        tool_info = [
            {"name": tool.name, "description": (tool.description or "").strip()}
            for tool in tools_resp.tools
        ]

        if list_only:
            print(
                json.dumps(
                    {"server": init.server_info.name, "tools": tool_info},
                    indent=2,
                )
            )
            return 0

        summary_res = await session.call_tool(
            "summarize_logs",
            {"path": log_path, "min_level": level},
            read_timeout_seconds=DEFAULT_TIMEOUT,
        )
        if summary_res.is_error:
            err = {"tool": "summarize_logs", "error": _err_text(summary_res)}
            print(json.dumps(err, indent=2))
            return 2

        context_res = await session.call_tool(
            "find_log_context",
            {"path": log_path, "query": query, "context_lines": context_lines},
            read_timeout_seconds=DEFAULT_TIMEOUT,
        )
        if context_res.is_error:
            err = {"tool": "find_log_context", "error": _err_text(context_res)}
            print(json.dumps(err, indent=2))
            return 2

        summary = _extract_payload(summary_res)
        context = _extract_payload(context_res)

        print(
            json.dumps(
                {
                    "server": init.server_info.name,
                    "summarize_logs": summary,
                    "find_log_context": context,
                },
                indent=2,
            )
        )
        return 0 if summary.get("passed", False) else 1


def _err_text(result: Any) -> str:
    if result.content and hasattr(result.content[0], "text"):
        return result.content[0].text
    return "Unknown tool error"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the LogLens MCP stdio client.")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Trusted root directory.")
    parser.add_argument("--log", default="sample_logs/app.log", help="Relative log file path.")
    parser.add_argument("--level", default="WARN", help="Minimum level for top_issues summary.")
    parser.add_argument("--query", default="req-4092", help="Search query for find_log_context.")
    parser.add_argument("--context", type=int, default=1, help="Context lines before and after.")
    parser.add_argument("--list", action="store_true", help="Only discover and list MCP tools.")
    args = parser.parse_args()

    try:
        code = asyncio.run(
            run_client(
                root=args.root,
                log_path=args.log,
                level=args.level,
                query=args.query,
                context_lines=args.context,
                list_only=args.list,
            )
        )
    except Exception as exc:
        print(f"Client error: {exc}", file=sys.stderr)
        code = 2
    raise SystemExit(code)


if __name__ == "__main__":
    main()
