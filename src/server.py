"""Local MCP server exposing read-only log analysis tools over stdio."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from logs import find_log_context as run_find_context
from logs import summarize_logs as run_summarize_logs


def build_server(root: Path) -> MCPServer:
    """Create a configured LogLens MCP server scoped to one root directory."""
    resolved_root = root.resolve()
    mcp = MCPServer(
        name="loglens-mcp",
        instructions=(
            "Read-only local log analyzer. Use summarize_logs for severity counts and "
            "recurring errors, then find_log_context to inspect specific lines or request IDs."
        ),
    )

    @mcp.tool()
    def summarize_logs(
        path: Annotated[
            str,
            Field(description="Relative path to a log file inside the root folder, e.g. app.log"),
        ],
        min_level: Annotated[
            str,
            Field(description="Lowest severity to group in top_issues (DEBUG..CRITICAL)."),
        ] = "WARN",
        top_n: Annotated[
            int,
            Field(ge=1, le=20, description="Maximum recurring issues to return (1-20)."),
        ] = 5,
    ) -> dict[str, Any]:
        """Summarize log counts, error rate, and top recurring issues (text or JSONL)."""
        try:
            return run_summarize_logs(resolved_root, path, min_level=min_level, top_n=top_n)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool()
    def find_log_context(
        path: Annotated[
            str,
            Field(description="Relative path to a log file inside the root folder."),
        ],
        query: Annotated[
            str,
            Field(description="Case-insensitive keyword, error message, or request ID to search."),
        ],
        context_lines: Annotated[
            int,
            Field(ge=0, le=5, description="Lines of surrounding context before and after (0-5)."),
        ] = 2,
        max_matches: Annotated[
            int,
            Field(ge=1, le=25, description="Maximum matches to return (1-25)."),
        ] = 10,
    ) -> dict[str, Any]:
        """Search a log file safely and return matching lines with surrounding context."""
        try:
            return run_find_context(
                resolved_root,
                path,
                query,
                context_lines=context_lines,
                max_matches=max_matches,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the LogLens MCP server over stdio.")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Trusted root directory containing log files (default: current directory).",
    )
    args = parser.parse_args()

    if not args.root.exists() or not args.root.is_dir():
        print(f"Error: root directory does not exist: {args.root}", file=sys.stderr)
        raise SystemExit(2)

    server = build_server(args.root)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
