"""
MCP Tool Agent - FastAPI demo app.

Shows the agent discovering tools from the MCP server and deciding
whether/which one to call for a given question, live, as it happens.
"""

import json
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

from src.agent.orchestrator import run_agent_stream

load_dotenv()

templates = Jinja2Templates(directory="ui/templates")


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title="MCP Tool Agent", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {})


@app.get("/agent/stream")
async def agent_stream(question: str):
    async def event_source():
        async for event in run_agent_stream(question):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(event_source(), media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.main:app", host="0.0.0.0", port=8004, reload=True)
