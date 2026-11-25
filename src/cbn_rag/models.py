"""Data shapes passed between pipeline stages."""

from dataclasses import asdict, dataclass, field


@dataclass
class Document:
    doc_id: str
    source: str  # file name inside data/raw
    title: str
    text: str
    page_starts: list[int]  # character offset where each page begins in `text`
    reference: str = ""  # e.g. BSD/DIR/GEN/LAB/12/045
    date: str = ""  # ISO YYYY-MM-DD
    url: str = ""  # where the PDF lives on cbn.gov.ng, when known


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    source: str
    title: str
    text: str
    page_start: int
    page_end: int
    chunk_index: int
    reference: str = ""
    date: str = ""
    url: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def metadata(self) -> dict:
        """Everything except the text, in the flat shape ChromaDB accepts."""
        meta = self.to_dict()
        del meta["text"]
        return meta


@dataclass
class ScoredChunk:
    chunk: Chunk
    score: float
    # Rank (1-based) the chunk had in each retriever before fusion; absent if not retrieved.
    ranks: dict[str, int] = field(default_factory=dict)
