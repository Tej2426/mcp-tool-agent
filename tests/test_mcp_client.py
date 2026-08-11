"""Tests for the MCP<->Groq schema translation and tool-result
extraction, using lightweight stand-ins for the real MCP SDK types
rather than a live MCP session."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.agent.mcp_client import call_tool, list_tools_as_groq_schema


class TestListToolsAsGroqSchema:
    @pytest.mark.asyncio
    async def test_translates_mcp_tools_to_groq_function_format(self):
        fake_tool = SimpleNamespace(
            name="ask_httpx_assistant",
            description="Ask about httpx.",
            input_schema={"type": "object", "properties": {"question": {"type": "string"}}},
        )
        session = SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=[fake_tool])))

        schema = await list_tools_as_groq_schema(session)

        assert len(schema) == 1
        assert schema[0]["type"] == "function"
        assert schema[0]["function"]["name"] == "ask_httpx_assistant"
        assert schema[0]["function"]["parameters"] == fake_tool.input_schema

    @pytest.mark.asyncio
    async def test_empty_description_becomes_empty_string_not_none(self):
        fake_tool = SimpleNamespace(name="t", description=None, input_schema={})
        session = SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=[fake_tool])))

        schema = await list_tools_as_groq_schema(session)

        assert schema[0]["function"]["description"] == ""


class TestCallTool:
    @pytest.mark.asyncio
    async def test_joins_text_content_blocks(self):
        content = [SimpleNamespace(text="hello"), SimpleNamespace(text="world")]
        session = SimpleNamespace(call_tool=AsyncMock(return_value=SimpleNamespace(content=content)))

        result = await call_tool(session, "some_tool", {"a": 1})

        assert result == "hello\nworld"
