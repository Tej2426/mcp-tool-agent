"""
Thin wrapper around the MCP client SDK: connect to the MCP server,
discover its tools, and call one by name. Kept separate from the
LLM tool-selection logic in orchestrator.py so "how we talk to MCP"
and "how we decide what to call" are independent, testable pieces.
"""

import json
import os
from contextlib import asynccontextmanager

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


def _mcp_url() -> str:
    return os.environ["MCP_SERVER_URL"].rstrip("/") + "/mcp"


@asynccontextmanager
async def mcp_session():
    """Open one MCP session for the duration of a single agent run.
    A fresh session per request is simpler to reason about than a
    long-lived pooled connection, and this agent isn't high-throughput
    enough to need the latter."""
    async with streamable_http_client(_mcp_url()) as streams:
        read, write = streams[0], streams[1]
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


async def list_tools_as_groq_schema(session: ClientSession) -> list[dict]:
    """Discover the MCP server's tools and translate them into the
    OpenAI/Groq function-calling tool format. This is the actual
    "agentic tool use" part - the agent doesn't know in advance what
    tools exist; it asks the MCP server, then hands whatever it finds
    to the LLM as its available actions."""
    result = await session.list_tools()
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.input_schema,
            },
        }
        for tool in result.tools
    ]


async def call_tool(session: ClientSession, name: str, arguments: dict) -> str:
    """Call an MCP tool by name and return its text result."""
    result = await session.call_tool(name, arguments)
    parts = [c.text for c in result.content if hasattr(c, "text")]
    return "\n".join(parts) if parts else json.dumps([c.model_dump() for c in result.content])
