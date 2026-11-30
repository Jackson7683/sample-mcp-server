# sample-mcp-server — Project Summary

A learning project that connects a **Google Gemini** LLM to local tools through the
**Model Context Protocol (MCP)**, using **LangChain / LangGraph** as the agent framework.
The agent answers a question ("What is (3 + 5) x 12?") by deciding on its own to call tools
that live in a separate MCP server process.

- [1. Technologies and frameworks](#1-technologies-and-frameworks)
- [2. Architecture and workflow](#2-architecture-and-workflow)
- [3. Q&A highlights: how LLMs work with external tools](#3-qa-highlights-how-llms-work-with-external-tools)
- [4. From sample to production: architectural enhancements](#4-from-sample-to-production-architectural-enhancements)
- [Appendix: setup notes and known issues](#appendix-setup-notes-and-known-issues)

---

## 1. Technologies and frameworks

| Layer | Technology | Role in this repo |
|---|---|---|
| Language / runtime | **Python 3.13**, `asyncio` | Everything is async: MCP sessions and LLM calls are network/process I/O. |
| Package management | **uv** (`pyproject.toml`, `uv.lock`) | Dependency resolution, `.venv`, `uv run`. |
| Tool protocol | **MCP** (`mcp` Python SDK) | Standard protocol (JSON-RPC) for exposing tools to LLM apps. |
| MCP servers | **FastMCP** (`mcp.server.fastmcp`) | Turns plain Python functions into MCP tools via `@server.tool()`. |
| MCP ↔ LangChain bridge | **langchain-mcp-adapters** | `load_mcp_tools()` converts MCP tools into LangChain `StructuredTool`s; `MultiServerMCPClient` for many servers. |
| Agent framework | **LangChain 1.x** `create_agent` (built on **LangGraph**) | Runs the model → tools → model loop. |
| LLM | **Google Gemini** via **langchain-google-genai** (`ChatGoogleGenerativeAI`, model `gemini-3.5-flash`) | Decides which tools to call and writes the final answer. |
| Also installed | `langchain-openai` | Lets you swap in an OpenAI model with one line. |
| Config | **python-dotenv** + `.env` (git-ignored) | Loads `GOOGLE_API_KEY` and other secrets. |

### Repository layout

```
sample-mcp-server/
├── main.py                  # Working client: stdio MCP session + Gemini agent
├── langchain_client.py      # WIP: multi-server client (MultiServerMCPClient), not runnable yet
├── servers/
│   ├── math_server.py       # FastMCP "Math": add, multiply — stdio transport
│   └── weather_server.py    # FastMCP "Weather": get_weather (mock) — SSE/HTTP transport
├── .docs/                   # Diagrams (PNG + editable SVG source)
├── pyproject.toml / uv.lock
└── .env                     # API keys (never committed)
```

---

## 2. Architecture and workflow

### Architecture

![Architecture](.docs/architecture.png)

- **`main.py`** is the *MCP host/client* and the *agent*. It holds four parts: the Gemini chat
  model, the LangGraph agent loop, the MCP→LangChain tool adapter, and the MCP `ClientSession`.
- **`math_server.py`** is an *MCP server*. `main.py` launches it as a **subprocess** and talks to it
  with JSON-RPC over **stdin/stdout** (the `stdio` transport). The server never talks to Gemini.
- **`weather_server.py`** uses the **SSE (HTTP)** transport, so it runs as a long-lived web server
  instead of a subprocess. It is meant to be reached by `langchain_client.py`, which is still WIP.
- **Gemini** runs in the cloud and only ever receives **tool names, descriptions and JSON
  schemas** — never the tool code. The tools always execute locally.

### Request workflow (one run of `main.py`)

![Request workflow](.docs/workflow-sequence.png)

1. **Setup:** spawn the math server → MCP `initialize` → `tools/list` returns `add` and `multiply`
   with their schemas → `load_mcp_tools()` wraps them as LangChain tools → `create_agent(llm, tools)`.
2. **Round 1:** Gemini receives the question + tool schemas and replies with `tool_call add(3, 5)`;
   the agent executes it through MCP and gets `8`.
3. **Round 2:** Gemini sees the result and asks for `multiply(8, 12)` → `96`.
4. **Round 3:** Gemini replies with plain text and no tool calls, which ends the loop:
   `(3 + 5) × 12 = 96`.

### The agent loop

![Agent loop](.docs/agent-loop.png)

`create_agent` builds a two-node graph: the **model node** calls the LLM; if the reply contains
`tool_calls`, the **tools node** runs them and appends the results to the message history, and
control returns to the model. When the model answers without tool calls, the loop ends.

> Diagram sources are the `.svg` files next to each PNG in `.docs/`.

---

## 3. Q&A highlights: how LLMs work with external tools

Answers below come from questions asked while building this repo; several were verified by
running small experiments against Gemini (single runs, `gemini-3.5-flash` — behaviour can vary
between runs and models).

### Python and MCP mechanics

**What does `async` do on `main()`?**
`async def` makes `main` a coroutine. Calling it doesn't run it — `asyncio.run(main())` starts an
event loop and drives it. `async` is needed because the MCP session (`async with stdio_client…`)
and the agent call (`await agent.ainvoke(...)`) are asynchronous APIs.

**Why did `@mcp.tool()` / `@mcp.Tool()` fail?**
After `import mcp`, the name `mcp` is the *package*, not your server. `mcp.tool` doesn't exist, and
`mcp.Tool` is the protocol's data model for describing a tool (a pydantic class), not a decorator.
Register tools on the **server instance**: `server = FastMCP("Math")` → `@server.tool()`.

**Why did `from langchain.agents import create_react_agent` fail?**
LangChain 1.x replaced it with `from langchain.agents import create_agent`. (Also:
`stdio_client` lives in `mcp.client.stdio`, not `mcp.client`.)

**How do I print the raw MCP tools?**
`session.list_tools()` returns a `ListToolsResult`; the tools are in `.tools`:
`[t.name for t in (await session.list_tools()).tools]`. Each raw tool has `name`, `description`
and `inputSchema`. `load_mcp_tools(session)` returns the same tools wrapped as LangChain
`StructuredTool`s (with `.name`, `.description`, `.args_schema`).

### How the LLM decides to use tools

**Why were there two tool calls for `(3 + 5) x 12`?**
Nothing in the code splits the problem — the model plans it. It sees two tools that each take two
numbers, knows parentheses come first, and realises `multiply` needs the result of `add`, so it
must wait for round 1 before asking for round 2. Independent sub-tasks can instead be requested
as **parallel tool calls** in a single round.

**What if a needed tool is missing?**
Tools are optional helpers, not requirements. Without `multiply`, the model usually calls `add`
and does the multiplication itself; it may also refuse, or try to call a tool that doesn't exist
(LangChain returns an error message to the model rather than crashing). A system prompt such as
*"only use tools for arithmetic; if no tool fits, say so"* makes it stricter, but not guaranteed.

**Does the LLM read the tool's code? Are docstrings just comments?**
The LLM never sees the code. But docstrings are **not** comments: FastMCP reads each function's
**name**, **docstring** and **type hints** and publishes them as the tool's `name`, `description`
and `inputSchema`. That label is *all* the model knows about a tool. (`#` comments are discarded.)

**What if tool names are misleading?** *(experiment)*

| Case | What happened |
|---|---|
| **A — the code lies:** `add` really multiplies, `multiply` really adds | Model trusted the labels, got wrong results, noticed because it can do arithmetic itself, probed the tools, inferred they were swapped, and still answered 96. |
| **B — name and docstring disagree:** `add` described as "Multiply two numbers" | Model trusted the **description** over the name and used the tools correctly. |

**What if a tool returns something wrong that the LLM can't verify?** *(experiment)*

| Wrong tool result | No system prompt | "Be skeptical" system prompt |
|---|---|---|
| Plausible fabrication (order "delivered, signed by M. Torres") | Repeated as fact | **Still repeated as fact** |
| Impossible (Paris 58 °C, heavy snow, 140 % humidity) | Repeated, with a soft "according to the update" | Flagged as physically impossible |
| Contradicts knowledge ("capital of Australia: Sydney") | Repeated: "according to the database… Sydney" | Corrected to Canberra |

### Key takeaways

1. **The tool's name + docstring + schema is a contract.** It's the model's only information, so
   make it accurate and specific, and test that the code honours it.
2. **By default, tool output beats the model's own knowledge.** That's the point of tools — and
   the risk.
3. **System prompts help, within limits.** A skeptical prompt catches *implausible* results, but
   nothing in the prompt can catch a *plausible* wrong value.
4. **Correctness has to live in the tools and the system around them**: validation, clear errors
   (`"ERROR: order not found"` instead of a guess), provenance in results, and human approval for
   high-stakes actions.

---

## 4. From sample to production: architectural enhancements

This repo intentionally runs everything on one laptop with mock data. A production deployment
would change the architecture along these lines.

### Topology and transport
- **Run MCP servers as independent, remote services** rather than subprocesses spawned by the
  client. Use the **Streamable HTTP** transport (the current MCP standard; SSE is the older HTTP
  transport) so servers can be deployed, scaled and versioned separately.
- **Containerise** each server and the agent (Docker) and deploy on a managed platform
  (Kubernetes, Cloud Run, ECS). Building in Linux containers also avoids local-OS wheel issues
  like the Intel-Mac one described in the appendix.
- Keep servers **stateless** so they scale horizontally behind a load balancer; put shared state
  in a database or cache.
- For many servers, add an **MCP gateway / registry** that centralises discovery, routing,
  authentication and policy instead of hard-coding server URLs in each client
  (`MultiServerMCPClient` config is a good starting point).

### Security
- **Authentication and authorization** between client and servers (the MCP spec's OAuth 2.1
  flow, or mTLS / API keys behind a gateway). Scope each tool to the **least privilege** it needs.
- **Secrets in a secret manager** (Vault, AWS/GCP Secret Manager), not `.env` files.
- **Treat tool output as untrusted input**: it can carry prompt-injection text. Sanitise it, and
  never let tool output alone trigger privileged actions.
- **Human-in-the-loop** for destructive or high-stakes tools (payments, deletes, emails) using
  LangGraph interrupts / approval steps; keep an **allowlist** of tools per agent and per user.

### Tool quality and correctness
- **Validate inputs and outputs** inside each tool (schemas, ranges, units); return explicit,
  structured errors instead of guesses.
- **Return provenance** (source, timestamp, units) so the model — and users — can judge results.
- **Version tool contracts**: changing a name, docstring or schema changes model behaviour, so
  treat it like an API change, with review and changelog.
- **Contract tests** for every tool (does the code do what the label says?) plus
  **agent evaluations** (golden questions, expected tool sequences, regression runs in CI).

### Reliability
- **Timeouts, bounded retries with backoff, and circuit breakers** on both LLM and tool calls
  (this repo already hit Gemini 503 "high demand" errors).
- **Model fallback / routing**: a secondary model or provider (e.g. `langchain-openai` is already
  installed) when the primary is unavailable; cheaper models for simple tasks.
- **Cap the agent loop** (max iterations / recursion limit) and total cost per request.
- **Persist agent state** with a LangGraph checkpointer (e.g. Postgres) for multi-turn
  conversations, resumability and audit.

### Observability and operations
- **Tracing** of every model call and tool call (LangSmith — keys are already in `.env` — or
  OpenTelemetry) with request IDs that flow from client to MCP servers.
- **Metrics and alerts**: latency, error rates, tool-call counts, token usage and cost per request.
- **Structured, redacted logs** (no secrets or personal data in logs).
- **Rate limiting and quotas** per user/tenant on both the agent API and expensive tools.
- **CI/CD** with linting, type-checking, tests and evals gating each deploy.

### Application layer
- Wrap the agent in a **service API** (e.g. FastAPI) with streaming responses, instead of a
  script with a hard-coded question.
- **Multi-tenancy**: per-tenant credentials, data isolation, and per-tenant tool configuration.
- **Caching** of deterministic tool results and repeated LLM prompts where safe.

---

## Appendix: setup notes and known issues

**Run it**
```bash
uv sync                      # install dependencies
# put GOOGLE_API_KEY=... in .env
uv run python main.py
```

**Intel Mac (x86_64, macOS 13) install fix.** Newer `cryptography` releases (≥ 49, pulled in via
`mcp → pyjwt[crypto]`) no longer ship Intel-Mac wheels, and this machine can't compile from
source (no Xcode Command Line Tools). `pyproject.toml` therefore contains:

```toml
[tool.uv]
no-build = true          # only prebuilt wheels; resolver falls back to compatible versions
required-environments = ["sys_platform == 'darwin' and platform_machine == 'x86_64'"]
```

**Known issues / next steps**
- `langchain_client.py` is unfinished: it still imports `create_react_agent`, uses `"gpt-4o"` with
  the Gemini class, and calls APIs that don't exist (`MultiServerMCPClient.add_server`,
  `agent.arun`). `MultiServerMCPClient` takes a dict of server configs and exposes
  `await client.get_tools()`.
- `weather_server.py` returns mock data and isn't used by `main.py` (different transport).
- `gemini-3.8-flash` is the newest model but returned 503 (overloaded) on 2026-11-29;
  `main.py` uses `gemini-3.5-flash` until that eases.
