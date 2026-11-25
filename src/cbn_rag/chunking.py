"""Split documents into overlapping chunks that remember which pages they came from."""

import hashlib
from bisect import bisect_right

from langchain_text_splitters import RecursiveCharacterTextSplitter

from .models import Chunk, Document

# Paragraph breaks first, then sentences, then words, so chunks end at natural boundaries.
SEPARATORS = ["\n\n", "\n", ". ", "; ", ", ", " ", ""]


def chunk_documents(docs: list[Document], chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=SEPARATORS,
        keep_separator="end",
        add_start_index=True,
        strip_whitespace=True,
    )
    chunks = []
    for doc in docs:
        for i, piece in enumerate(splitter.create_documents([doc.text])):
            start = piece.metadata["start_index"]
            end = start + len(piece.page_content)
            key = f"{doc.doc_id}:{chunk_size}:{chunk_overlap}:{i}:{piece.page_content}"
            chunks.append(
                Chunk(
                    chunk_id=hashlib.sha1(key.encode()).hexdigest()[:20],
                    doc_id=doc.doc_id,
                    source=doc.source,
                    title=doc.title,
                    text=piece.page_content,
                    page_start=_page_at(doc.page_starts, start),
                    page_end=_page_at(doc.page_starts, max(start, end - 1)),
                    chunk_index=i,
                    reference=doc.reference,
                    date=doc.date,
                    url=doc.url,
                )
            )
    return chunks


def indexable_text(chunk: Chunk) -> str:
    """The text that gets embedded and keyword-indexed.

    Prefixing each chunk with its circular's title and reference means a chunk that
    only says "the limit is N500,000" still matches a query about cash withdrawals.
    """
    header = chunk.title
    if chunk.reference:
        header += f" ({chunk.reference})"
    return f"{header}\n{chunk.text}"


def _page_at(page_starts: list[int], offset: int) -> int:
    """1-based page number containing a character offset."""
    return max(1, bisect_right(page_starts, offset))
