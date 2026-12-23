# LogLens MCP

This local Model Context Protocol (MCP) server lets an AI client inspect application log files without uploading them or pasting entire files into a prompt. It summarizes severity counts and recurring errors, and pulls surrounding lines around a keyword or request ID.

A common problem is a 10 MB server log where only a handful of lines explain why a request failed. Instead of sending the whole file to an LLM, **LogLens MCP** exposes two focused read-only tools over `stdio` so the client asks only for the summary and matching context it needs.

[Implementation plan](Plan.md) · [MCP fundamentals and communication](docs/MCP.md) · [Evidence folder](docs/evidence/)

## Quick start

Use Python 3.12 and [uv](https://docs.astral.sh/uv/getting-started/installation/). Clone the project and run the commands below. `uv sync --locked` installs the official Python MCP SDK and Pydantic alongside pytest and Ruff.

```sh
git clone https://github.com/dineshsugumar-01/loglens-mcp.git
cd loglens-mcp
uv sync --locked
uv run python src/client.py --list
uv run python src/client.py
uv run pytest -q
```

The first client command lists the two MCP tools. The second runs both tools against `sample_logs/app.log`, returning a severity summary (grouping the 3 recurring DB timeouts) and context lines around `req-4092`.

## Inspect another log file

The client launches and stops the server automatically over `stdio`. No background server, API key, database, or login is required.

```sh
uv run python src/client.py --root "." --log sample_logs/service.jsonl --query req-9002
uv run python src/client.py --root "../my-app" --log logs/app.log --level ERROR --query timeout --context 2
```

Exit code **0** means no `ERROR` or `CRITICAL` entries were found (`"passed": true`). **1** means the log contains errors to investigate. **2** signals a tool or input error (missing file, blocked path traversal, invalid severity level, or empty query).

## Architecture

```mermaid
flowchart LR
  U[Developer] --> C
  subgraph H[Host application in client.py]
    C[Python SDK ClientSession]
  end
  C <-->|JSON-RPC over stdio| S[MCPServer in server.py]
  S --> SUM[summarize_logs]
  S --> CTX[find_log_context]
  SUM --> F[Trusted local log file]
  CTX --> F
```

The host chooses one trusted root directory. The client performs the MCP handshake, discovers tool schemas via `tools/list`, and calls each tool with `tools/call`. Both tools are strictly read-only.

To connect another MCP host (such as MCP Inspector or a desktop AI client), select `stdio`, point to this environment's Python executable, and pass the absolute path to `src/server.py`, followed by `--root` and the folder containing your logs:

```sh
npx @modelcontextprotocol/inspector \
  .venv/bin/python src/server.py --root "$(pwd)"
```

## Tool reference

| Tool | Input | Result |
|---|---|---|
| `summarize_logs` | `path` (relative file), `min_level` (`DEBUG`–`CRITICAL`, default `WARN`), `top_n` (`1`–`20`, default `5`). | Returns `passed`, `level_counts`, `error_count`, `error_rate_pct`, and grouped `top_issues` with line numbers and timestamps. |
| `find_log_context` | `path` (relative file), `query` (case-insensitive literal text), `context_lines` (`0`–`5`, default `2`), `max_matches` (`1`–`25`, default `10`). | Returns `total_matches`, `returned_matches`, `truncated`, and matching lines with `before` and `after` context. |

Example arguments:

```json
{"path": "sample_logs/app.log", "min_level": "WARN", "top_n": 5}
```

```json
{"path": "sample_logs/app.log", "query": "req-4092", "context_lines": 1}
```

## Scope and safety

- **Local and read-only:** Only files inside `--root` can be read. Absolute paths, `..` traversal, symlinks, directories, and files larger than 2 MB are rejected with clear tool errors.
- **Safe search:** `find_log_context` uses case-insensitive literal substring matching rather than arbitrary regular expressions.
- **Supported formats:** Plain-text logs (`TIMESTAMP LEVEL [service] message`) and JSON Lines (`.jsonl` with `level`, `message`/`msg`, optional `timestamp`/`service`).
- **Grouping:** `summarize_logs` replaces `req-...` IDs with `<req-id>` before counting so identical failures across different requests group together cleanly.
- **Screenshots:** Save MCP Inspector or rendered client captures inside [docs/evidence/](docs/evidence/).

## Project files

| Location | Responsibility |
|---|---|
| [src/logs.py](src/logs.py) | Path validation, text/JSONL parser, summary, and context search. |
| [src/server.py](src/server.py) | MCP Python SDK v2 server exposing both tools with Pydantic schemas. |
| [src/client.py](src/client.py) | Python SDK host/client that runs discovery and tool calls over `stdio`. |
| [tests/test_loglens.py](tests/test_loglens.py) | Unit tests, safety checks, and live `stdio` MCP integration tests. |
| [sample_logs/](sample_logs/) | Small demo plain-text and JSONL logs for quick testing. |
| [docs/MCP.md](docs/MCP.md) | Answers to MCP fundamentals and execution flow questions. |
