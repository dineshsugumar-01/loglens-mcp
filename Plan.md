# Implementation Plan — LogLens MCP

Goal: Build a small, genuinely useful local MCP server and client modeled on clean, minimal Python design—no databases, web frameworks, or unnecessary layers.

## Steps

1. **Core logic (`src/logs.py`)**
   - Enforce safe file access inside a single `--root` directory (block absolute paths, `..` traversal, symlinks, and files over 2 MB).
   - Parse both plain-text log lines and JSON Lines (`.jsonl`).
   - Implement `summarize_logs` (level counts, error rate, recurring issue grouping).
   - Implement `find_log_context` (literal case-insensitive search with surrounding lines).
2. **MCP Server (`src/server.py`)**
   - Expose both functions as tools using official MCP Python SDK v2 (`MCPServer`) over `stdio`.
   - Use typed `Annotated` parameters with Pydantic `Field` constraints and docstrings so `tools/list` returns clean JSON schemas.
   - Return string-keyed dictionaries for structured output.
3. **MCP Client (`src/client.py`)**
   - Launch `src/server.py` as a subprocess via `StdioServerParameters`.
   - Complete the handshake, run `tools/list`, call both tools, print formatted JSON, and exit with `0` (clean), `1` (errors found), or `2` (tool/runtime error).
4. **Verification (`tests/test_loglens.py`)**
   - Unit test text logs, JSONL logs, clean logs, context windows, and security rejections.
   - Run an end-to-end live `stdio` MCP integration test verifying discovery, structured results, and error handling.
5. **Documentation**
   - Write `README.md`, `docs/MCP.md`, and keep `docs/evidence/` ready for MCP Inspector screenshots.
