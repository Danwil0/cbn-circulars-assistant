"""The two indexes: ChromaDB for semantic search and BM25 for exact keyword matches.

The chunk texts live in a JSONL file; that file is the source of truth. ChromaDB keeps
the vectors, and the BM25 index is rebuilt from the JSONL in memory at start-up
(fast for tens of thousands of chunks, and nothing is pickled to disk).
"""

import json
from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings
from rank_bm25 import BM25Okapi

from .chunking import indexable_text
from .models import Chunk
from .text import tokenize


class ChunkStore:
    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.by_id = {c.chunk_id: c for c in chunks}

    @classmethod
    def load(cls, path: Path) -> "ChunkStore":
        if not path.exists():
            return cls([])
        with path.open(encoding="utf-8") as f:
            return cls([Chunk(**json.loads(line)) for line in f if line.strip()])

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for chunk in self.chunks:
                f.write(json.dumps(chunk.to_dict(), ensure_ascii=False) + "\n")
        tmp.replace(path)  # atomic, so a crash mid-write never leaves a half-written index

    def __len__(self) -> int:
        return len(self.chunks)


class IndexMismatch(RuntimeError):
    pass


class DenseIndex:
    def __init__(self, path: Path, collection: str, embedder_name: str, rebuild_on_mismatch: bool = False):
        path.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=str(path), settings=ChromaSettings(anonymized_telemetry=False)
        )
        self.collection_name = collection
        self.embedder_name = embedder_name
        self.collection = self._open(rebuild_on_mismatch)

    def _open(self, rebuild_on_mismatch: bool):
        # list_collections() returns names in newer Chroma releases, Collection objects in older ones.
        existing = {getattr(c, "name", c) for c in self.client.list_collections()}
        if self.collection_name in existing:
            collection = self.client.get_collection(self.collection_name, embedding_function=None)
            built_with = (collection.metadata or {}).get("embedder")
            if built_with == self.embedder_name:
                return collection
            # Vectors from a different model or size can't be compared with new queries.
            if not rebuild_on_mismatch:
                raise IndexMismatch(
                    f"The vector index was built with {built_with} but the current embedder is "
                    f"{self.embedder_name}. Run `cbn-rag ingest` to rebuild it."
                )
            self.client.delete_collection(self.collection_name)
        return self.client.create_collection(
            self.collection_name,
            metadata={"hnsw:space": "cosine", "embedder": self.embedder_name},
            embedding_function=None,
        )

    def ids(self) -> set[str]:
        return set(self.collection.get(include=[])["ids"])

    def upsert(self, chunks: list[Chunk], embeddings: list[list[float]], batch: int = 500) -> None:
        for i in range(0, len(chunks), batch):
            part = chunks[i : i + batch]
            self.collection.upsert(
                ids=[c.chunk_id for c in part],
                embeddings=embeddings[i : i + batch],
                documents=[c.text for c in part],
                metadatas=[c.metadata() for c in part],
            )

    def delete(self, ids: list[str]) -> None:
        if ids:
            self.collection.delete(ids=ids)

    def search(self, query_embedding: list[float], k: int) -> list[tuple[str, float]]:
        """(chunk_id, cosine similarity), best first."""
        count = self.collection.count()
        if count == 0:
            return []
        result = self.collection.query(
            query_embeddings=[query_embedding], n_results=min(k, count), include=["distances"]
        )
        return [(cid, 1.0 - dist) for cid, dist in zip(result["ids"][0], result["distances"][0])]


class SparseIndex:
    def __init__(self, chunks: list[Chunk]):
        self.ids = [c.chunk_id for c in chunks]
        corpus = [tokenize(indexable_text(c)) for c in chunks]
        self.bm25 = BM25Okapi(corpus) if corpus else None

    def search(self, query: str, k: int) -> list[tuple[str, float]]:
        """(chunk_id, BM25 score), best first. Chunks sharing no query terms are left out."""
        tokens = tokenize(query)
        if self.bm25 is None or not tokens:
            return []
        scores = self.bm25.get_scores(tokens)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [(self.ids[i], float(scores[i])) for i in ranked if scores[i] > 0]
