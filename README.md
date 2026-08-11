# MCP Tool Agent

> An agent that discovers and calls tools dynamically over the Model Context Protocol — instead of every new agent needing its own hardcoded integration for every capability it wants to use.

## The problem

Project 3's support agent calls Project 1's RAG API through a function
written specifically for that one integration. That's fine for one agent
and one tool, but it doesn't scale: every new agent that wants to use
that same capability needs its own bespoke wiring, and every new
capability needs its own bespoke client code in every agent that wants
it. For a company running multiple internal AI tools, that's N×M
integration work instead of N+M.

**Who this is for:** any team building more than one AI agent or
assistant that needs to share capabilities — internal tools, data
sources, or APIs — without rewriting the integration for each new
consumer.

## What it does

This project exposes two existing systems as standardized tools over the
**Model Context Protocol** (MCP):

- `ask_httpx_assistant` — wraps [Project 1](https://github.com/Tej2426/rag-assistant)'s
  RAG API
- `get_eval_quality_summary` — wraps [Project 2](https://github.com/Tej2426/llm-eval-harness)'s
  quality metrics API

An agent then connects to that MCP server, **discovers what tools are
available at runtime** (it has no hardcoded knowledge of them), and uses
Groq's function-calling to decide whether a given question needs a tool
and which one — then calls it through the MCP protocol, not a direct
HTTP integration.

The demo UI shows this live: tool discovery, the model's tool choice,
the MCP call, and the synthesized final answer, one step at a time.

## Why this is a meaningfully different skill from Project 3

Project 3 is a fixed graph: the code decides "if answerable, call
research" — the routing logic is written by hand for that one tool.
Here, the set of available tools isn't known until runtime (the agent
asks the MCP server what it can do), and *which* tool to use for a given
question is an LLM decision via function-calling, not a hardcoded
branch. Add a third tool to the MCP server and this agent starts using
it with zero code changes on the agent side — that's the actual point
of a protocol instead of a direct integration.

## Architecture

```
MCP Server (src/mcp_server/server.py, port 8003)
  - ask_httpx_assistant   -> calls Project 1's /api/query
  - get_eval_quality_summary -> calls Project 2's /api/runs

Agent (src/agent/orchestrator.py)
  1. Connect to the MCP server, list_tools() -> discovered dynamically
  2. Call Groq with those tools as function-calling options
  3. If the model requests a tool call: invoke it via MCP, feed the
     result back, ask Groq again (WITHOUT tools this time - forcing a
     text answer rather than another tool-call attempt)
  4. If no tool was needed: use the direct answer

Demo UI (src/main.py, port 8004)
  - Server-Sent Events stream of each step as the agent runs
```

## Two bugs worth knowing about (found building this)

- **MCP SDK API drift**: the installed SDK version renamed
  `Tool.inputSchema` to `Tool.input_schema` and `FastMCP` to
  `MCPServer` compared to older tutorials/docs. Verified the actual
  installed API via introspection before writing code against it,
  rather than assuming — the same class of bug that showed up
  repeatedly working through Project 1's inherited scaffold.
- **Tool-then-answer prompting**: passing the tool list to Groq again on
  the follow-up call (after a tool result) caused Llama to emit another
  tool-call-shaped string as plain text instead of synthesizing an
  answer. Fixed by not offering tools on that second call, forcing a
  text response.

## Running it

Requires Project 1 and Project 2 running (the MCP tools call their live
APIs).

```bash
pip install -e ".[dev]"
cp .env.example .env
# set MCP_SERVER_URL, RAG_API_URL/KEY, EVAL_API_URL, GROQ_API_KEY

# terminal 1: the MCP server
uvicorn src.mcp_server.server:app --port 8003

# terminal 2: the agent + demo UI
uvicorn src.main:app --port 8004
# open http://localhost:8004
```

## Testing

```bash
python -m pytest tests/ -v
```

6 tests: MCP-to-Groq tool schema translation, tool result extraction,
and the full agent loop (MCP and Groq both mocked) for the no-tool,
single-tool, and trace-ordering cases.

## Known limitations

- Single sequential tool call per turn — no parallel or chained
  multi-tool calls within one response yet.
- No conversation memory across turns.
- The MCP server here only wraps two existing HTTP APIs; a fuller
  demonstration would add a tool with no existing REST equivalent, to
  show MCP earning its keep beyond "another way to call an API."

## License

MIT — see [LICENSE](LICENSE).
