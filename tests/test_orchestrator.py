"""Tests for the agent loop's decision-making, with MCP and Groq both
mocked - these test whether the orchestrator calls the right things in
the right order, not the real MCP server or LLM's behavior."""

import json
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import pytest

from src.agent.orchestrator import run_agent_stream

FAKE_TOOLS_SCHEMA = [
    {"type": "function", "function": {"name": "ask_httpx_assistant", "description": "", "parameters": {}}},
]


@asynccontextmanager
async def fake_mcp_session():
    yield object()  # opaque - orchestrator only passes this through to mocked functions


def _tool_call_message(name: str, arguments: dict):
    return {
        "role": "assistant",
        "tool_calls": [{
            "id": "call_1",
            "function": {"name": name, "arguments": json.dumps(arguments)},
        }],
    }


class TestRunAgentStream:
    @pytest.mark.asyncio
    async def test_no_tool_needed_answers_directly(self):
        with patch("src.agent.orchestrator.mcp_session", fake_mcp_session), \
             patch("src.agent.orchestrator.list_tools_as_groq_schema", new=AsyncMock(return_value=FAKE_TOOLS_SCHEMA)), \
             patch("src.agent.orchestrator._call_groq", new=AsyncMock(
                 return_value={"role": "assistant", "content": "Hi there!"}
             )) as mock_groq:
            events = [e async for e in run_agent_stream("hello")]

        assert events[-1]["type"] == "done"
        assert events[-1]["answer"] == "Hi there!"
        assert events[-1]["tools_used"] == []
        # only one Groq call needed when no tool is used
        assert mock_groq.call_count == 1

    @pytest.mark.asyncio
    async def test_tool_call_flow_calls_mcp_and_synthesizes_answer(self):
        first_response = _tool_call_message("ask_httpx_assistant", {"question": "how do I stream?"})
        second_response = {"role": "assistant", "content": "Use .stream()."}

        with patch("src.agent.orchestrator.mcp_session", fake_mcp_session), \
             patch("src.agent.orchestrator.list_tools_as_groq_schema", new=AsyncMock(return_value=FAKE_TOOLS_SCHEMA)), \
             patch("src.agent.orchestrator.call_tool", new=AsyncMock(return_value="grounded answer text")) as mock_call_tool, \
             patch("src.agent.orchestrator._call_groq", new=AsyncMock(
                 side_effect=[first_response, second_response]
             )) as mock_groq:
            events = [e async for e in run_agent_stream("how do I stream a response?")]

        assert events[-1]["type"] == "done"
        assert events[-1]["answer"] == "Use .stream()."
        assert events[-1]["tools_used"] == ["ask_httpx_assistant"]
        mock_call_tool.assert_called_once()
        # second Groq call must NOT be offered tools - see orchestrator.py's
        # note on why passing tools again caused the model to misbehave
        second_call_kwargs = mock_groq.call_args_list[1]
        assert second_call_kwargs.args[1:] == () or "tools" not in second_call_kwargs.kwargs

    @pytest.mark.asyncio
    async def test_trace_includes_discover_tools_step(self):
        with patch("src.agent.orchestrator.mcp_session", fake_mcp_session), \
             patch("src.agent.orchestrator.list_tools_as_groq_schema", new=AsyncMock(return_value=FAKE_TOOLS_SCHEMA)), \
             patch("src.agent.orchestrator._call_groq", new=AsyncMock(
                 return_value={"role": "assistant", "content": "ok"}
             )):
            events = [e async for e in run_agent_stream("hello")]

        steps = [e for e in events if e["type"] == "step"]
        assert steps[0]["node"] == "discover_tools"
        assert "ask_httpx_assistant" in steps[0]["summary"]
