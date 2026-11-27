"""FastAPI-Microservice für den Semantic-Layer-Agenten."""

import time
from typing import Any, Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from haystack.dataclasses import ChatMessage
from pydantic import BaseModel

from .agent import get_agent
from .catalog import catalog_as_prompt, get_catalog
from .config import settings

app = FastAPI(title="Semantic Layer Agent", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    question: str
    model: str | None = None
    history: list[HistoryMessage] = []


class ToolStep(BaseModel):
    tool: str
    arguments: dict[str, Any]
    result: str | None = None
    error: bool = False


class ChatResponse(BaseModel):
    answer: str
    model: str
    # Alle erfolgreich ausgeführten Cube-Queries dieses Laufs: {query, sql, data}
    results: list[dict[str, Any]] = []
    attempts: list[dict[str, Any]] = []
    steps: list[ToolStep] = []
    exit_reason: str | None = None
    token_usage: dict[str, Any] | None = None
    duration_s: float


@app.get("/health")
def health() -> dict[str, Any]:
    status: dict[str, Any] = {"agent": "ok"}
    for name, url in {"cube": settings.cube_api_url + "/meta", "llm": settings.llm_base_url + "/models"}.items():
        try:
            r = httpx.get(url, headers={"Authorization": settings.cube_api_token}, timeout=5)
            status[name] = "ok" if r.status_code == 200 else f"HTTP {r.status_code}"
        except httpx.HTTPError as e:
            status[name] = f"unreachable: {e}"
    return status


@app.get("/models")
def models() -> dict[str, Any]:
    return {"models": settings.llm_models, "default": settings.default_model}


@app.get("/catalog")
def catalog(refresh: bool = False) -> dict[str, Any]:
    try:
        return get_catalog(force=refresh)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Cube not reachable: {e}") from e


@app.get("/catalog/prompt", response_class=PlainTextResponse)
def catalog_prompt() -> str:
    """Die Katalog-Darstellung, die das LLM im System-Prompt sieht."""
    return catalog_as_prompt(get_catalog())


def _tool_steps(messages: list[ChatMessage]) -> list[ToolStep]:
    results = {
        m.tool_call_result.origin.id: m.tool_call_result
        for m in messages
        if m.tool_call_result is not None
    }
    steps = []
    for m in messages:
        for call in m.tool_calls:
            res = results.get(call.id)
            steps.append(ToolStep(
                tool=call.tool_name,
                arguments=call.arguments,
                result=str(res.result) if res else None,
                error=bool(res and res.error),
            ))
    return steps


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    model = req.model or settings.default_model
    if model not in settings.llm_models:
        raise HTTPException(400, f"Unknown model '{model}'. Allowed: {settings.llm_models}")

    messages = [
        ChatMessage.from_user(h.content) if h.role == "user" else ChatMessage.from_assistant(h.content)
        for h in req.history
    ]
    messages.append(ChatMessage.from_user(req.question))

    start = time.perf_counter()
    try:
        result = await get_agent(model).run_async(
            messages=messages, catalog=catalog_as_prompt(get_catalog())
        )
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Cube not reachable: {e}") from e

    last = result.get("last_message")
    return ChatResponse(
        answer=(last.text if last and last.text else "") or "(no answer)",
        model=model,
        results=result.get("cube_results") or [],
        attempts=result.get("cube_attempts") or [],
        steps=_tool_steps(result.get("messages", [])),
        exit_reason=result.get("exit_reason"),
        token_usage=result.get("token_usage"),
        duration_s=round(time.perf_counter() - start, 2),
    )
