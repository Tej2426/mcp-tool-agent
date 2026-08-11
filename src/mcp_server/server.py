"""
MCP server exposing Project 1 (the httpx Q&A assistant) and Project 2
(the eval quality harness) as standardized tools.

WHY THIS INSTEAD OF WHAT PROJECT 3 DID:
Project 3's agent calls Project 1's API through a hardcoded httpx.post()
written specifically for that one integration. That works, but every new
tool needs its own bespoke wiring, and every new agent/client that wants
those same capabilities has to write its own integration from scratch.

Exposing capabilities as MCP tools means any MCP-compatible client -
this project's own agent, Claude Desktop, Claude Code, a teammate's
unrelated agent - can discover and call them through one standard
protocol, without knowing anything about how Project 1 or 2 are actually
implemented. The integration is written once, here, not once per client.
"""

import os

import httpx
from dotenv import load_dotenv
from mcp.server import MCPServer

load_dotenv()

server = MCPServer(
    "portfolio-tools",
    description="Tools backed by the httpx Q&A assistant and its quality evaluation harness.",
)


@server.tool()
async def ask_httpx_assistant(question: str) -> str:
    """Ask a question about the httpx Python HTTP library (its source
    code and documentation) and get a grounded, cited answer."""
    rag_url = os.environ["RAG_API_URL"].rstrip("/")
    api_key = os.environ.get("RAG_API_KEY", "")

    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            f"{rag_url}/api/query",
            headers={"X-API-Key": api_key} if api_key else {},
            json={"question": question},
        )
        response.raise_for_status()
        data = response.json()

    sources = ", ".join(sorted({s["source"] for s in data["sources"]}))
    return f"{data['answer']}\n\n(Grounded in: {sources})"


@server.tool()
async def get_eval_quality_summary() -> str:
    """Get the most recent automated quality evaluation of the httpx
    Q&A assistant - faithfulness, relevancy, groundedness, and refusal
    accuracy scores from the latest test run."""
    eval_url = os.environ["EVAL_API_URL"].rstrip("/")

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(f"{eval_url}/api/runs")
        response.raise_for_status()
        runs = response.json()

    if not runs:
        return "No evaluation runs have been recorded yet."

    latest = runs[0]
    return (
        f"Latest evaluation run ({latest['n_questions']} questions): "
        f"faithfulness {latest['avg_faithfulness']:.1f}/5, "
        f"relevancy {latest['avg_relevancy']:.1f}/5, "
        f"groundedness {latest['avg_groundedness']:.1f}/5, "
        f"refusal accuracy {latest['refusal_accuracy'] * 100:.0f}%."
    )


app = server.streamable_http_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8003)
