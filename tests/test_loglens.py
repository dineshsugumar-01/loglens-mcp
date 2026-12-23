"""Unit and live stdio MCP integration tests for LogLens MCP."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from logs import find_log_context, summarize_logs  # noqa: E402

SERVER_PATH = Path(__file__).resolve().parent.parent / "src" / "server.py"
SAMPLE_ROOT = Path(__file__).resolve().parent.parent


def test_summarize_text_log_and_grouping() -> None:
    result = summarize_logs(SAMPLE_ROOT, "sample_logs/app.log", min_level="WARN", top_n=5)
    assert result["passed"] is False
    assert result["level_counts"]["ERROR"] == 4
    assert result["level_counts"]["CRITICAL"] == 1
    assert result["error_count"] == 5
    # All 3 DB timeout entries with different req-* IDs group into one recurring issue.
    top = result["top_issues"][0]
    assert top["count"] == 3
    assert "Timeout connecting to primary database" in top["message"]


def test_summarize_jsonl_log() -> None:
    result = summarize_logs(SAMPLE_ROOT, "sample_logs/service.jsonl", min_level="ERROR")
    assert result["passed"] is False
    assert result["level_counts"]["ERROR"] == 2
    assert result["top_issues"][0]["count"] == 2
    assert result["top_issues"][0]["message"] == "Payment gateway timeout"


def test_clean_log_passes(tmp_path: Path) -> None:
    clean = tmp_path / "ok.log"
    clean.write_text("2026-12-23 10:00:00 INFO [app] All systems healthy\n", encoding="utf-8")
    result = summarize_logs(tmp_path, "ok.log")
    assert result["passed"] is True
    assert result["error_count"] == 0
    assert result["error_rate_pct"] == 0.0


def test_find_log_context_returns_surrounding_lines() -> None:
    result = find_log_context(SAMPLE_ROOT, "sample_logs/app.log", "req-4092", context_lines=1)
    assert result["total_matches"] == 3
    first = result["matches"][0]
    assert first["line_no"] == 6
    assert "Connection pool" in first["before"][0]
    assert "Failed to save order" in first["after"][0]


def test_safety_rejects_traversal_symlinks_and_bad_inputs(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside_secret.log"
    outside.write_text("ERROR secret\n", encoding="utf-8")
    link = tmp_path / "escape.log"
    link.symlink_to(outside)

    try:
        with pytest.raises(ValueError, match="traversal"):
            summarize_logs(tmp_path, "../outside_secret.log")
        with pytest.raises(ValueError, match="relative"):
            summarize_logs(tmp_path, str(outside))
        with pytest.raises(ValueError, match="Symlink"):
            summarize_logs(tmp_path, "escape.log")
        with pytest.raises(ValueError, match="Invalid level"):
            summarize_logs(tmp_path, "missing.log", min_level="NOPE")
        with pytest.raises(ValueError, match="empty"):
            find_log_context(tmp_path, "ok.log", "   ")
    finally:
        outside.unlink(missing_ok=True)


def test_live_stdio_mcp_discovery_and_execution() -> None:
    async def exercise() -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(SERVER_PATH), "--root", str(SAMPLE_ROOT)],
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.server_info.name == "loglens-mcp"

            listed = await session.list_tools()
            names = {tool.name for tool in listed.tools}
            assert names == {"summarize_logs", "find_log_context"}

            summary = await session.call_tool(
                "summarize_logs", {"path": "sample_logs/app.log"}
            )
            assert not summary.is_error
            payload = summary.structured_content or json.loads(summary.content[0].text)
            assert payload["error_count"] == 5

            bad = await session.call_tool(
                "find_log_context",
                {"path": "sample_logs/app.log", "query": ""},
            )
            assert bad.is_error
            assert "empty" in bad.content[0].text.lower()

    asyncio.run(exercise())
