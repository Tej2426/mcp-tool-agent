"""
The agent loop: given a question, ask Groq (with the MCP-discovered
tools as its available actions) whether to call a tool, call it via
MCP if so, then ask Groq again with the tool's result to produce the
final answer. This is deliberately different from Project 3's fixed
graph - there's no hardcoded "if answerable, call research node" - the
LLM decides which tool (if any) to use, chosen from whatever the MCP
server happens to expose right now.
"""

import asyncio
import json
import os

import httpx

from src.agent.mcp_client import call_tool, list_tools_as_groq_schema, mcp_session

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "llama-3.3-70b-versatile"

SYSTEM_PROMPT = """You are a helpful assistant with access to tools for answering questions about the \
httpx Python library and its quality metrics. Use a tool when the question needs specific information \
you don't already have. Answer directly, without a tool, for general conversation that doesn't need them.

If a tool's result starts with "Error", tell the user the tool call failed and what the error was - \
do not answer the question anyway from your own general knowledge as if the tool had succeeded."""


async def _call_groq(messages: list[dict], tools: list[dict] | None = None) -> dict:
    """`tools=None` forces a plain text response - used for the
    follow-up call after a tool result, where the model should
    synthesize an answer, not attempt another tool call. Passing tools
    again at that point led Llama to emit a tool-call-shaped string
    into the text content instead of a real tool_calls response."""
    max_retries = 3
    payload = {"model": MODEL, "messages": messages, "temperature": 0.1}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    async with httpx.AsyncClient(timeout=30) as client:
        for attempt in range(max_retries):
            response = await client.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
                json=payload,
            )
            if response.status_code == 429 and attempt < max_retries - 1:
                retry_after = float(response.headers.get("retry-after", 2 ** attempt))
                await asyncio.sleep(retry_after)
                continue
            response.raise_for_status()
            return response.json()["choices"][0]["message"]


async def run_agent_stream(question: str):
    """Yield a trace event per step, then a final 'done' event with the
    answer and which tools (if any) were used."""
    async with mcp_session() as session:
        tools = await list_tools_as_groq_schema(session)
        yield {
            "type": "step", "node": "discover_tools",
            "summary": f"Discovered {len(tools)} tool(s) via MCP: {', '.join(t['function']['name'] for t in tools)}",
        }

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ]

        assistant_message = await _call_groq(messages, tools)
        tool_calls = assistant_message.get("tool_calls") or []

        if not tool_calls:
            yield {"type": "step", "node": "respond", "summary": "Answered directly - no tool needed"}
            yield {"type": "done", "answer": assistant_message["content"], "tools_used": []}
            return

        messages.append(assistant_message)
        tools_used = []

        for tool_call in tool_calls:
            name = tool_call["function"]["name"]
            arguments = json.loads(tool_call["function"]["arguments"] or "{}")
            yield {
                "type": "step", "node": "call_tool",
                "summary": f"Calling `{name}({arguments})` via MCP",
            }

            result_text = await call_tool(session, name, arguments)
            tools_used.append(name)
            yield {
                "type": "step", "node": "tool_result",
                "summary": f"`{name}` returned {len(result_text)} characters",
            }

            messages.append({
                "role": "tool",
                "tool_call_id": tool_call["id"],
                "content": result_text,
            })

        final_message = await _call_groq(messages)
        yield {"type": "step", "node": "respond", "summary": f"Generated final answer using {len(tools_used)} tool result(s)"}
        yield {"type": "done", "answer": final_message["content"], "tools_used": tools_used}
