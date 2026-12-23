"""Log parsing, safe path checks, summary, and context search for LogLens MCP."""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAX_LOG_BYTES = 2 * 1024 * 1024  # 2 MB safety cap for local inspection

LEVELS = ("DEBUG", "INFO", "WARN", "ERROR", "CRITICAL")
LEVEL_RANK = {name: index for index, name in enumerate(LEVELS)}
LEVEL_ALIASES = {"WARNING": "WARN", "FATAL": "CRITICAL", "ERR": "ERROR"}

# Matches lines like: 2026-12-23 09:04:15 ERROR [db] Timeout connecting...
TEXT_LOG_RE = re.compile(
    r"^(?:(?P<timestamp>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?)\s+)?"
    r"(?P<level>DEBUG|INFO|WARNING|WARN|ERROR|ERR|CRITICAL|FATAL)\b"
    r"(?:\s+\[(?P<service>[^\]]+)\])?"
    r"[:\-\s]*(?P<message>.*)$",
    re.IGNORECASE,
)

# Normalize per-request IDs so identical recurring errors group together cleanly.
REQUEST_ID_RE = re.compile(r"\breq-[a-zA-Z0-9_-]+\b")


@dataclass(frozen=True)
class LogEntry:
    line_no: int
    raw: str
    timestamp: str | None
    level: str | None
    service: str | None
    message: str


def normalize_level(level: str) -> str:
    """Validate and normalize a log severity level."""
    cleaned = level.strip().upper()
    cleaned = LEVEL_ALIASES.get(cleaned, cleaned)
    if cleaned not in LEVEL_RANK:
        allowed = ", ".join(LEVELS)
        raise ValueError(f"Invalid level '{level}'. Choose one of: {allowed}.")
    return cleaned


def resolve_safe_log_path(root: Path, relative_path: str) -> Path:
    """Resolve a relative log path inside root, blocking traversal and symlinks."""
    if not relative_path or not relative_path.strip():
        raise ValueError("Log path cannot be empty.")

    raw_path = Path(relative_path.strip())
    if raw_path.is_absolute():
        raise ValueError("Use a relative path inside the configured root folder.")
    if ".." in raw_path.parts:
        raise ValueError("Path traversal ('..') is not allowed.")

    root_resolved = root.resolve()
    candidate = root_resolved / raw_path

    # Reject symlinks anywhere along the target path so files outside root stay unreachable.
    if candidate.is_symlink():
        raise ValueError("Symlink log files are not allowed.")

    resolved = candidate.resolve()
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError("Path escapes the configured root folder.") from exc

    if not resolved.exists():
        raise ValueError(f"Log file not found: {relative_path}")
    if not resolved.is_file():
        raise ValueError(f"Path is not a regular file: {relative_path}")
    if resolved.stat().st_size > MAX_LOG_BYTES:
        raise ValueError(f"Log file exceeds the {MAX_LOG_BYTES // (1024 * 1024)} MB safety limit.")

    return resolved


def parse_log_line(line_no: int, raw: str) -> LogEntry:
    """Parse one plain-text or JSON Lines log entry."""
    stripped = raw.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            data = json.loads(stripped)
            if isinstance(data, dict):
                raw_level = str(data.get("level", "")).strip().upper()
                level = LEVEL_ALIASES.get(raw_level, raw_level)
                level = level if level in LEVEL_RANK else None
                timestamp = data.get("timestamp") or data.get("time") or data.get("ts")
                service = data.get("service") or data.get("logger")
                message = str(data.get("message") or data.get("msg") or stripped)
                return LogEntry(
                    line_no=line_no,
                    raw=raw,
                    timestamp=str(timestamp) if timestamp is not None else None,
                    level=level,
                    service=str(service) if service is not None else None,
                    message=message.strip(),
                )
        except json.JSONDecodeError:
            pass

    match = TEXT_LOG_RE.match(stripped)
    if match:
        raw_level = match.group("level").upper()
        return LogEntry(
            line_no=line_no,
            raw=raw,
            timestamp=match.group("timestamp"),
            level=LEVEL_ALIASES.get(raw_level, raw_level),
            service=match.group("service"),
            message=match.group("message").strip(),
        )

    return LogEntry(
        line_no=line_no,
        raw=raw,
        timestamp=None,
        level=None,
        service=None,
        message=stripped,
    )


def _read_entries(log_file: Path) -> list[LogEntry]:
    text = log_file.read_text(encoding="utf-8", errors="replace")
    return [parse_log_line(i, line) for i, line in enumerate(text.splitlines(), start=1)]


def _group_key(message: str) -> str:
    return REQUEST_ID_RE.sub("<req-id>", message).strip()


def summarize_logs(
    root: Path,
    relative_path: str,
    min_level: str = "WARN",
    top_n: int = 5,
) -> dict[str, Any]:
    """Summarize log severities, error rate, and top recurring issues."""
    target_level = normalize_level(min_level)
    if not 1 <= top_n <= 20:
        raise ValueError("top_n must be between 1 and 20.")

    log_file = resolve_safe_log_path(root, relative_path)
    entries = _read_entries(log_file)

    level_counts: Counter[str] = Counter()
    issue_counts: Counter[tuple[str, str]] = Counter()
    issue_meta: dict[tuple[str, str], dict[str, Any]] = {}

    for entry in entries:
        if entry.level is None:
            continue
        level_counts[entry.level] += 1
        if LEVEL_RANK[entry.level] >= LEVEL_RANK[target_level]:
            key = (entry.level, _group_key(entry.message))
            issue_counts[key] += 1
            if key not in issue_meta:
                issue_meta[key] = {
                    "level": entry.level,
                    "message": key[1],
                    "first_line": entry.line_no,
                    "last_line": entry.line_no,
                    "first_timestamp": entry.timestamp,
                    "last_timestamp": entry.timestamp,
                }
            else:
                issue_meta[key]["last_line"] = entry.line_no
                if entry.timestamp:
                    issue_meta[key]["last_timestamp"] = entry.timestamp

    parsed_total = sum(level_counts.values())
    error_total = level_counts["ERROR"] + level_counts["CRITICAL"]
    error_rate = round((error_total / parsed_total) * 100, 1) if parsed_total else 0.0

    top_issues = [
        {**issue_meta[key], "count": count}
        for key, count in issue_counts.most_common(top_n)
    ]

    return {
        "file": relative_path.replace("\\", "/"),
        "passed": error_total == 0,
        "total_lines": len(entries),
        "parsed_entries": parsed_total,
        "level_counts": {level: level_counts.get(level, 0) for level in LEVELS},
        "error_count": error_total,
        "error_rate_pct": error_rate,
        "min_level": target_level,
        "top_issues": top_issues,
    }


def find_log_context(
    root: Path,
    relative_path: str,
    query: str,
    context_lines: int = 2,
    max_matches: int = 10,
) -> dict[str, Any]:
    """Search a log file literally (case-insensitive) and return surrounding lines."""
    term = query.strip()
    if not term:
        raise ValueError("Search query cannot be empty.")
    if not 0 <= context_lines <= 5:
        raise ValueError("context_lines must be between 0 and 5.")
    if not 1 <= max_matches <= 25:
        raise ValueError("max_matches must be between 1 and 25.")

    log_file = resolve_safe_log_path(root, relative_path)
    lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    needle = term.lower()

    matches: list[dict[str, Any]] = []
    total_hits = 0

    for idx, line in enumerate(lines):
        if needle in line.lower():
            total_hits += 1
            if len(matches) < max_matches:
                start = max(0, idx - context_lines)
                end = min(len(lines), idx + context_lines + 1)
                matches.append(
                    {
                        "line_no": idx + 1,
                        "line": line,
                        "before": lines[start:idx],
                        "after": lines[idx + 1 : end],
                    }
                )

    return {
        "file": relative_path.replace("\\", "/"),
        "query": term,
        "total_matches": total_hits,
        "returned_matches": len(matches),
        "truncated": total_hits > len(matches),
        "matches": matches,
    }
