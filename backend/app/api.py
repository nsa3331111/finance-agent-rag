"""HTTP API (FastAPI). Serves the built front end too, so one process runs the whole demo."""

from __future__ import annotations

from pathlib import Path

import logging
import os

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, guardrails, settings, tracing
from .agent import ask, variance_review
from .data import PERIOD, load_chunks
from .limits import AnswerCache, RateLimiter, cache_key

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(message)s")

app = FastAPI(title="finance-agent-rag", version=__version__)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"],
                   expose_headers=["X-Trace-Id", "Retry-After"])

limiter = RateLimiter(settings.rate_limit_per_minute())
cache = AnswerCache(settings.cache_ttl_seconds(), settings.cache_max_entries())


def _client(request: Request) -> str:
    if settings.trust_forwarded_for():
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    tamper: bool = Field(default=False, description="Demo only: alter one figure before verification to show the gate holding it.")


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "version": __version__, "mode": settings.mode(), "retriever": settings.retriever(), "period": PERIOD,
            "input_guard": settings.input_guard(), "rate_limit_per_min": limiter.capacity, "cache_ttl_seconds": cache.ttl}


@app.post("/api/ask")
def api_ask(req: AskRequest, request: Request, response: Response):
    allowed, wait = limiter.allow(_client(request))
    if not allowed:
        retry = max(1, int(wait + 0.999))
        return JSONResponse({"detail": f"Too many questions from this address. Try again in {retry} s."},
                            status_code=429, headers={"Retry-After": str(retry)})
    with tracing.start_trace("POST /api/ask", mode=settings.mode()) as trace:
        response.headers["X-Trace-Id"] = trace.trace_id
        # Key on the redacted question, so a cached entry never holds personal data.
        key = cache_key(settings.mode(), guardrails.redact(req.question))
        if not req.tamper:
            with tracing.span("cache.lookup") as sp:
                hit = cache.get(key)
                if sp is not None:
                    sp.attributes["hit"] = hit is not None
            if hit is not None:
                tracing.annotate(cached=True, status=hit["status"])
                return {**hit, "cached": True, "trace_id": trace.trace_id, "cached_from_trace": hit["trace_id"]}
        try:
            result = ask(req.question, tamper_answer=req.tamper).to_dict()
        except RuntimeError as exc:  # e.g. Bedrock not configured
            tracing.annotate(error="RuntimeError")
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if not req.tamper:
            cache.put(key, result)
        tracing.annotate(cached=False)
        return {**result, "cached": False}


@app.get("/api/traces/{trace_id}")
def api_trace(trace_id: str) -> dict:
    found = tracing.STORE.get(trace_id)
    if found is None:
        raise HTTPException(status_code=404, detail="No such trace in this process (traces are kept in memory).")
    return found


@app.get("/api/variance-review")
def api_variance_review() -> dict:
    try:
        return variance_review()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/policies")
def api_policies() -> list[dict]:
    return [{"id": c.id, "document": c.doc_title, "section": c.heading, "text": c.text} for c in load_chunks()]


# Built UI: backend/static (packaged for Lambda by `make package`) or frontend/dist (local dev build).
_HERE = Path(__file__).resolve()
DIST = next((p for p in (_HERE.parents[1] / "static", _HERE.parents[2] / "frontend" / "dist") if (p / "index.html").exists()), None)
if DIST is not None:
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        return FileResponse(DIST / "index.html")
