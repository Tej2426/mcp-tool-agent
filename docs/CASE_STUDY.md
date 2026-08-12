# Case Study: MCP Tool Agent

## Business Problem

**Client scenario:** an org has built two internal AI capabilities
(Project 1's RAG assistant, Project 2's quality-eval API). A third team
wants to build a new agent that uses both. The obvious path — write a
bespoke HTTP client for each API inside the new agent — works, but
doesn't scale: every new agent that wants those capabilities needs its
own integration code, and every new capability needs its own client code
written into every agent that wants it. For an org running more than one
or two AI tools, that's N×M integration work instead of N+M.

**Who has this problem:** any organization building more than one AI
agent or assistant that needs to share capabilities — internal tools,
data sources, or APIs — without rewriting the integration for every new
consumer.

## Solution

Expose existing capabilities (Project 1, Project 2) as standardized
tools over the **Model Context Protocol**, then build an agent that
connects to the MCP server, discovers whatever tools happen to be
available *at runtime* (no compile-time knowledge of them), and uses LLM
function-calling to decide whether and which tool a given question
needs.

## Architecture

```
MCP Server (exposes Project 1 + Project 2 as tools)
  - ask_httpx_assistant        -> Project 1's /api/query
  - get_eval_quality_summary   -> Project 2's /api/runs

Agent
  1. Connect to MCP server, list_tools() -> discovered dynamically
  2. Call Groq with those tools as function-calling options
  3. If a tool call is requested: invoke via MCP, feed result back,
     ask Groq again WITHOUT tools offered (forces a text answer)
  4. If no tool needed: use the direct answer

Demo UI: SSE trace of discovery -> tool choice -> MCP call -> answer
```

## Key Architectural Decisions (ADR Log)

### ADR-001: MCP over direct HTTP integrations (the actual point of the project)
**Decision:** wrap Project 1 and Project 2 behind a protocol server
instead of writing this agent's tool-calling code directly against their
REST APIs.
**Why:** the integration is written once, at the MCP server, not once
per consumer. Add a third tool to the server and this agent starts using
it with zero code changes on the agent side — verified as true, not
just claimed, since the agent's tool list comes entirely from
`list_tools()` at connection time.
**Trade-off:** an extra network hop and process (the MCP server itself)
compared to calling the REST APIs directly — a real cost for a project
this size, justified specifically by the multi-consumer/multi-tool
scenario it's meant to demonstrate, not by this project's own scale
alone.

### ADR-002: Dynamic LLM tool selection over Project 3's hardcoded graph
**Decision:** which tool (if any) to call is a Groq function-calling
decision made per-request, not a hardcoded routing branch.
**Context:** this is the actual capability difference from Project 3.
Project 3's graph has code that says "if answerable, call research" —
written by hand for that one tool. Here, the set of available tools
isn't known until the agent asks the MCP server, and the LLM picks among
whatever it finds.
**Trade-off:** less predictable/auditable than Project 3's explicit
graph — a genuine trade: dynamic discovery buys flexibility at the cost
of the same control-flow transparency Project 3 deliberately has. Both
patterns are legitimate; which one fits depends on whether the tool set
is actually expected to change.

### ADR-003: Don't offer tools again on the follow-up call after a tool result
**Decision:** the second Groq call (synthesizing an answer from a tool's
result) is made with no `tools` parameter at all.
**Context:** this was not the original design — passing the tool list
again on that second call caused the model to emit a tool-call-shaped
string as plain text instead of a real answer, discovered by actually
running the flow end-to-end and inspecting the output, not anticipated.
**Why the fix works:** forcing a text-only response for the synthesis
step matches what that step is actually for — there's no reason for the
model to consider calling a tool again once it already has the result it
asked for.

## AI Engineering Notes

- **Tool discovery and tool selection are two separable AI-adjacent
  problems.** Discovery (what tools exist) is protocol/infrastructure —
  MCP handles it, no AI involved. Selection (which tool, if any, for
  this question) is genuinely an LLM decision. Keeping these separate is
  what makes the "add a tool with zero agent code changes" claim true.
- **Where this project deliberately does NOT add more AI:** the MCP
  server's tool implementations are plain HTTP wrappers around Project 1
  and 2's existing APIs — no LLM involved in the server itself. AI
  appears exactly once, at the agent's tool-selection decision.

## Engineering Challenges Solved

- **MCP SDK API had changed since older documentation/tutorials** —
  `FastMCP` renamed to `MCPServer`, `Tool.inputSchema` renamed to
  `Tool.input_schema`, `streamablehttp_client` renamed to
  `streamable_http_client`. Caught by writing a minimal smoke-test
  server+client round trip and inspecting the actual installed package's
  API via `inspect.signature()` before writing the real project against
  it — the same lesson learned repeatedly across this portfolio: verify
  an installed dependency's real API rather than trust memorized/
  documented signatures that may have drifted.
- **A genuine cross-project bug**, discovered only because this project
  actually called Project 2's live API: an incomplete eval run could
  surface as "the latest run" with missing score fields, and this
  project's `get_eval_quality_summary` tool crashed with a raw
  `KeyError` reading it. Root-caused and fixed in Project 2, not papered
  over locally — the correct fix lives where the bad data originates.
- **Missing `load_dotenv()`** in the standalone MCP server process (a
  separate Python process from the FastAPI demo app) meant an env var
  loaded fine in one process and was silently missing in the other —
  caught by testing the actual tool call in isolation, not just the
  full agent flow, which made the failure mode ambiguous at first.

## Results

- 6/6 tests passing: MCP-to-Groq schema translation, tool result
  extraction, and full agent-loop decision logic (no-tool, single-tool,
  trace-ordering), all with MCP and Groq mocked
- Verified live, all three paths: RAG tool call, quality-summary tool
  call, and no-tool conversational response

## Known Limitations

- Single sequential tool call per turn — no parallel or chained
  multi-tool calls within one response yet
- No conversation memory across turns
- The MCP server here only wraps two existing HTTP APIs; a fuller
  demonstration would add a tool with no existing REST equivalent, to
  show MCP earning its keep beyond "another way to call an API"

## Future Roadmap (Phase 2)

- A tool with no REST equivalent (e.g. direct filesystem or database
  access exposed safely via MCP) to demonstrate MCP's value beyond
  wrapping existing APIs
- Multi-tool chaining within a single turn
- Authentication/authorization on the MCP server itself for a
  multi-consumer scenario

---

## Interview Readiness

**30-second explanation:** "An agent that discovers and calls tools at
runtime over the Model Context Protocol, instead of every agent needing
its own hardcoded integration for every capability it wants to use."

**2-minute explanation:** the N×M integration problem multiple AI tools
create, MCP as the standardization layer, and the concrete proof point
(add a tool to the server, the agent uses it with zero code changes).

**5-minute technical explanation:** walk the three-part architecture
(MCP server wrapping two existing projects, the agent's discover→
select→call→synthesize loop, the demo UI's SSE trace) and the
`tools=None` fix on the synthesis call as a concrete example of
observed-not-assumed behavior.

**Deep technical explanation:** defend ADR-002 (dynamic selection vs.
Project 3's hardcoded graph) as a real trade-off between flexibility and
auditability, not "the newer approach is automatically better."

**AI explanation:** the LLM's only job in this system is the tool-
selection decision — discovery is protocol-level, tool execution is
plain HTTP; this narrow scoping of what the AI actually decides is
deliberate.

**Engineering trade-offs at 10x scale:** the MCP server would need
authentication/authorization if exposed beyond a single trusted agent;
tool execution would need timeout/circuit-breaker patterns per
downstream service; a registry of multiple MCP servers (not just one)
would need a discovery layer of its own.

**Failure scenario:** if the MCP server is unreachable, tool discovery
fails before the agent can even ask the LLM anything — currently
surfaces as an unhandled exception in the SSE stream rather than a
graceful "tools unavailable, answering from general knowledge" fallback,
a real, named gap.

**Business explanation:** a company with more than one internal AI tool
would pay for this pattern specifically because it turns "N agents × M
tools" integration work into "N + M" — each capability integrated once,
each new agent free to use everything that already exists.
