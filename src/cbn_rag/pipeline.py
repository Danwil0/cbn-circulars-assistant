"""Wire the stages together: ingest files into both indexes, and answer questions."""

import logging
from dataclasses import dataclass, field

from google import genai
from google.genai import types

from .catalogue import load_catalogue
from .chunking import chunk_documents, indexable_text
from .citations import verify
from .config import Settings
from .embeddings import DailyQuotaExceeded, Embedder, GeminiEmbedder
from .generation import ABSTAIN_MESSAGE, ABSTAIN_TOKEN, Generator, GeminiGenerator
from .indexes import ChunkStore, DenseIndex, SparseIndex
from .models import ScoredChunk
from .ocr import PageOCR
from .parsing import load_documents
from .retrieval import HybridRetriever, Mode

log = logging.getLogger(__name__)


class MissingAPIKey(RuntimeError):
    pass


def gemini_client(settings: Settings) -> genai.Client:
    if not settings.gemini_api_key:
        raise MissingAPIKey("Set GEMINI_API_KEY in your environment or .env file.")
    timeout = types.HttpOptions(timeout=settings.request_timeout * 1000)  # milliseconds
    return genai.Client(api_key=settings.gemini_api_key, http_options=timeout)


@dataclass
class IngestReport:
    documents: int
    chunks: int
    embedded: int  # new chunks sent to the embedding API
    removed: int  # chunks dropped because their file changed or was deleted
    pending: int = 0  # chunks still waiting because today's embedding quota ran out
    warnings: list[str] = field(default_factory=list)


EMBED_BATCH = 50


def parse_corpus(settings: Settings):
    """Read every file in data/raw into Documents, using the catalogue and OCR when present."""
    catalogue = {e.filename: e for e in load_catalogue(settings.catalogue_path)}
    ocr = PageOCR(settings.ocr_dir) if settings.ocr and PageOCR.available() else None
    return load_documents(settings.raw_dir, catalogue, ocr)


def ingest(settings: Settings, embedder: Embedder, limit: int | None = None, only: str = "") -> IngestReport:
    """Parse data/raw, then bring both indexes in line with it.

    Chunk IDs are content hashes, so re-running only embeds chunks that are new or
    changed, which keeps re-ingests cheap when you add a few circulars.
    """
    docs, warnings = parse_corpus(settings)
    chunks = chunk_documents(docs, settings.chunk_size, settings.chunk_overlap)
    log.info("Parsed %d documents into %d chunks", len(docs), len(chunks))

    dense = DenseIndex(settings.chroma_dir, settings.collection, embedder.name, rebuild_on_mismatch=True)
    existing = dense.ids()
    wanted = {c.chunk_id for c in chunks}
    new = [c for c in chunks if c.chunk_id not in existing]
    # Newest circulars first, so an ingest cut short by a quota covers the rules people ask about most.
    new.sort(key=lambda c: c.date, reverse=True)
    stale = sorted(existing - wanted)

    # Embed and store in batches, so a rate limit or crash part-way keeps the work done so far.
    embedded = 0
    todo = [c for c in new if only.lower() in c.source.lower()]  # e.g. only="tax" does the tax laws first
    todo = todo if limit is None else todo[:limit]  # a limit leaves some of the day's quota for questions
    for i in range(0, len(todo), EMBED_BATCH):
        batch = todo[i : i + EMBED_BATCH]
        try:
            vectors = embedder.embed_documents([indexable_text(c) for c in batch])
        except DailyQuotaExceeded:
            warnings.append(
                f"Today's embedding quota ran out with {len(new) - embedded} chunks to go. "
                "Run `cbn-rag ingest` again tomorrow; it carries on from here."
            )
            break
        dense.upsert(batch, vectors)
        embedded += len(batch)
        log.info("Indexed %d/%d new chunks", embedded, len(new))
    dense.delete(stale)
    # The keyword index is built from this file, so it only lists chunks that also have a vector.
    indexed = dense.ids()
    ChunkStore([c for c in chunks if c.chunk_id in indexed]).save(settings.chunks_path)

    return IngestReport(len(docs), len(chunks), embedded, len(stale), len(new) - embedded, warnings)


class RAGPipeline:
    def __init__(self, settings: Settings, embedder: Embedder, generator: Generator):
        self.settings = settings
        self.embedder = embedder
        self.generator = generator
        self.reload()

    @classmethod
    def from_settings(cls, settings: Settings) -> "RAGPipeline":
        client = gemini_client(settings)
        embedder = GeminiEmbedder(client, settings.embedding_model, settings.embedding_dim)
        generator = GeminiGenerator(client, settings.generation_model, settings.temperature, settings.fallback_model)
        return cls(settings, embedder, generator)

    def reload(self) -> None:
        """(Re)load the indexes from disk, e.g. after an ingest."""
        s = self.settings
        self.store = ChunkStore.load(s.chunks_path)
        self.retriever = HybridRetriever(
            store=self.store,
            dense=DenseIndex(s.chroma_dir, s.collection, self.embedder.name),
            sparse=SparseIndex(self.store.chunks),
            embedder=self.embedder,
            candidate_k=s.candidate_k,
            fusion=s.fusion,
            rrf_k=s.rrf_k,
            dense_weight=s.dense_weight,
            sparse_weight=s.sparse_weight,
        )

    def ingest(self, limit: int | None = None, only: str = "") -> IngestReport:
        report = ingest(self.settings, self.embedder, limit, only)
        self.reload()
        return report

    def search(self, query: str, top_k: int | None = None, mode: Mode = "hybrid") -> list[ScoredChunk]:
        return self.retriever.search(query, top_k or self.settings.top_k, mode)

    def answer(
        self,
        question: str,
        top_k: int | None = None,
        mode: Mode = "hybrid",
        history: list[tuple[str, str]] | None = None,
    ) -> dict:
        """Answer a question. `history` is earlier (question, answer) pairs in the same chat.

        A follow-up like "and for corporates?" can't be searched as it stands, so it is
        first rewritten into a standalone question using the history.
        """
        query = question
        if history and hasattr(self.generator, "condense"):
            query = self.generator.condense(question, history) or question
        sources = self.search(query, top_k, mode)
        if not sources:
            return _result(question, ABSTAIN_MESSAGE, [], abstained=True)

        text = self.generator.generate(query, sources)
        if not text or ABSTAIN_TOKEN in text:
            return _result(question, ABSTAIN_MESSAGE, sources, abstained=True)

        check = verify(text, sources)
        return _result(question, text, sources, abstained=False, verification=check.to_dict())


def source_dict(n: int, sc: ScoredChunk) -> dict:
    c = sc.chunk
    return {
        "n": n,
        "title": c.title,
        "source": c.source,
        "reference": c.reference,
        "date": c.date,
        "url": c.url,
        "pages": [c.page_start, c.page_end],
        "score": round(sc.score, 4),
        "ranks": sc.ranks,
        "text": c.text,
    }


def _result(question, answer, sources, abstained, verification=None) -> dict:
    return {
        "question": question,
        "answer": answer,
        "abstained": abstained,
        "sources": [source_dict(n, sc) for n, sc in enumerate(sources, start=1)],
        "verification": verification,
    }
