"""HTTP API. Run with `cbn-rag serve` or `uvicorn cbn_rag.api:app`."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .config import get_settings
from .pipeline import RAGPipeline, source_dict
from .retrieval import Mode


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=50)
    mode: Mode = "hybrid"


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=20)
    mode: Mode = "hybrid"


def create_app(pipeline: RAGPipeline | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.pipeline = pipeline or RAGPipeline.from_settings(get_settings())
        app.state.ingest_lock = asyncio.Lock()
        yield

    app = FastAPI(
        title="CBN Circulars RAG",
        description="Ask questions about Central Bank of Nigeria circulars and get cited answers.",
        version="0.1.0",
        lifespan=lifespan,
    )

    def _pipeline(request: Request) -> RAGPipeline:
        return request.app.state.pipeline

    @app.get("/health")
    def health(request: Request):
        p = _pipeline(request)
        return {
            "status": "ok",
            "chunks_indexed": len(p.store),
            "generation_model": p.settings.generation_model,
            "embedder": p.embedder.name,
            "fusion": p.settings.fusion,
        }

    @app.post("/search")
    def search(body: SearchRequest, request: Request):
        """Retrieval only: see what each retriever finds, without calling the LLM."""
        hits = _pipeline(request).search(body.query, body.top_k, body.mode)
        return {"query": body.query, "mode": body.mode, "results": [source_dict(n, h) for n, h in enumerate(hits, 1)]}

    @app.post("/ask")
    def ask(body: AskRequest, request: Request):
        p = _pipeline(request)
        if len(p.store) == 0:
            raise HTTPException(409, "The index is empty. Add PDFs to data/raw and run ingest first.")
        return p.answer(body.question, body.top_k, body.mode)

    @app.post("/ingest")
    async def ingest(request: Request):
        """Re-index data/raw. Only new or changed chunks are embedded."""
        lock: asyncio.Lock = request.app.state.ingest_lock
        if lock.locked():
            raise HTTPException(409, "An ingest is already running.")
        async with lock:
            report = await asyncio.to_thread(_pipeline(request).ingest)
        return asdict(report)

    return app


app = create_app()
