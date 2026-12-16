"""HTTP API (FastAPI). Serves the built front end too, so one process runs the whole demo."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, settings
from .agent import ask, variance_review
from .data import PERIOD, load_chunks

app = FastAPI(title="finance-agent-rag", version=__version__)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    tamper: bool = Field(default=False, description="Demo only: alter one figure before verification to show the gate holding it.")


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "version": __version__, "mode": settings.mode(), "retriever": settings.retriever(), "period": PERIOD}


@app.post("/api/ask")
def api_ask(req: AskRequest) -> dict:
    try:
        return ask(req.question, tamper_answer=req.tamper).to_dict()
    except RuntimeError as exc:  # e.g. Bedrock not configured
        raise HTTPException(status_code=503, detail=str(exc)) from exc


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
