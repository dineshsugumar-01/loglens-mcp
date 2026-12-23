# MCP Fundamentals & Communication Flow

Answers written in plain words using **LogLens MCP** as the concrete example.

Official reference: https://modelcontextprotocol.io/

---

## 1. What is MCP and why is it useful?

The **Model Context Protocol (MCP)** is an open standard that lets AI applications connect to external tools, files, and services through one consistent interface.

Instead of pasting huge log files directly into an AI chat—or writing custom glue code for every AI tool—you expose small, focused capabilities once through an MCP server. Any MCP-compatible host (MCP Inspector, a desktop AI app, or a custom Python client) can discover and call those tools safely on demand.

## 2. What are Host, Client, and Server?

- **Host:** The application the user interacts with (such as `src/client.py`, MCP Inspector, or an AI desktop client). It decides which server to launch and enforces permissions.
- **Client:** The protocol layer inside the Host (`ClientSession` from the Python SDK). It opens a 1:1 connection to a server, negotiates capabilities, lists tools, and sends tool calls.
- **Server:** A small standalone program (`src/server.py`) that exposes capabilities—here `summarize_logs` and `find_log_context`—over JSON-RPC.

## 3. What are MCP Tools, Resources, and Prompts?

- **Tools:** Executable functions an AI model or user can invoke (for example, `summarize_logs` and `find_log_context`).
- **Resources:** Read-only URI-addressed data exposed to provide context (for example, a static config or file directory). LogLens focuses purely on **Tools** to stay minimal and purposeful.
- **Prompts:** Reusable instruction templates stored on the server to guide a recurring workflow.

## 4. How does an MCP client communicate with an MCP server?

They exchange **JSON-RPC 2.0** messages over a transport:
- **`stdio` (used here):** The Host launches `src/server.py` as a subprocess and talks over `stdin` and `stdout`. Diagnostic messages go to `stderr` so they never mix with JSON-RPC frames.
- **`streamable-http`:** Used when the server runs remotely over HTTP instead of locally.

## 5. Difference between traditional API integration and MCP

| Aspect | Traditional API | MCP |
|---|---|---|
| Discovery | Hardcoded from docs/OpenAPI | Dynamic at runtime via `tools/list` |
| Reuse | Custom code per app × service | One server works with any MCP host |
| Scope | General web endpoints | Standardized Tools, Resources, Prompts |
| Local workflows | Usually requires ports/HTTP | Runs cleanly over `stdio` with no open port |

---

## Step-by-Step Execution Process

1. **Connect:** `src/client.py` starts `src/server.py --root <dir>` using `stdio_client` and sends `initialize`. The server responds with its name (`loglens-mcp`) and capabilities.
2. **Discover tools:** The client calls `tools/list`. `MCPServer` builds JSON Schemas automatically from Python type hints, `Field` constraints, and docstrings in `src/server.py`.
3. **Select and execute:** The host selects `summarize_logs` (or `find_log_context`) and sends `tools/call` with arguments such as `{"path": "sample_logs/app.log", "min_level": "WARN"}`.
4. **Process request:** `src/server.py` calls `src/logs.py`, validates the path is inside `--root` (blocking traversal, symlinks, and oversized files), parses each line safely, and builds the result dictionary. Invalid inputs raise `ValueError`, which the SDK converts into an MCP error response (`is_error: true`).
5. **Return result:** The server sends the structured JSON-RPC response back over `stdout`. The client reads `structured_content` (or text content), prints it cleanly, and returns exit code `0`, `1`, or `2`.

```mermaid
flowchart LR
  U[Developer] --> C
  subgraph H[Host in client.py]
    C[ClientSession]
  end
  C <-->|initialize / tools/list / tools/call| S[MCPServer in server.py]
  S --> L[src/logs.py]
  L --> F[Local log file inside --root]
```
