"""Shared fixtures. Nothing here calls Gemini: embeddings and answers are faked."""

import hashlib
import math
import re
from pathlib import Path

import pytest

from cbn_rag.config import Settings
from cbn_rag.models import ScoredChunk
from cbn_rag.pipeline import RAGPipeline

# Small synthetic circulars, written for tests only.
CIRCULARS = {
    "cash_withdrawal_2022.txt": """CENTRAL BANK OF NIGERIA

Ref: BSD/DIR/PUB/LAB/015/003

6th December, 2022

RE: REVIEW OF CASH-BASED TRANSACTIONS

The maximum cash withdrawal over the counter by individuals and corporate organisations per week shall be N100,000 and N500,000 respectively.

Withdrawals above these limits shall attract processing fees of 5% and 10% respectively.""",
    "recapitalisation_2024.txt": """CENTRAL BANK OF NIGERIA

Ref: FPR/DIR/PUB/CIR/001/085

March 28, 2024

RE: REVIEW OF MINIMUM CAPITAL REQUIREMENTS FOR BANKS

Commercial banks with international authorisation shall maintain a minimum capital of N500 billion.
Commercial banks with national authorisation shall maintain a minimum capital of N200 billion.

All banks are required to comply with the new requirements by March 31, 2026.""",
    "fx_reporting.txt": """CENTRAL BANK OF NIGERIA

Ref: TED/FEM/FPC/GEN/01/012

15th June, 2023

RE: FOREIGN EXCHANGE TRANSACTION REPORTING
\fAuthorised dealers shall report every foreign exchange transaction to the Trade and Exchange Department within 24 hours.
\fFailure to report shall attract a penalty of N2 million per day.""",
}


class FakeEmbedder:
    """Deterministic bag-of-words hashing embedder, so dense search behaves sensibly offline."""

    name = "fake@128"

    def __init__(self, dim: int = 128):
        self.dim = dim
        self.calls = 0

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            v[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dim] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts):
        self.calls += len(texts)
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)


class FakeGenerator:
    """Returns a scripted answer, or cites the first source's first sentence."""

    def __init__(self, reply: str | None = None):
        self.reply = reply
        self.seen: list[tuple[str, list[ScoredChunk]]] = []

    def generate(self, question, sources):
        self.seen.append((question, sources))
        if self.reply is not None:
            return self.reply
        first = sources[0].chunk.text.split("\n\n")[-1].split(". ")[0].rstrip(".")
        return f"{first}. [1]"


@pytest.fixture
def raw_dir(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    raw.mkdir()
    for name, text in CIRCULARS.items():
        (raw / name).write_text(text, encoding="utf-8")
    return raw


@pytest.fixture
def settings(tmp_path: Path, raw_dir: Path) -> Settings:
    return Settings(
        gemini_api_key="unused",
        raw_dir=raw_dir,
        index_dir=tmp_path / "index",
        catalogue_path=tmp_path / "catalogue.json",
        ocr=False,
        collection="test_circulars",
        chunk_size=300,
        chunk_overlap=50,
        candidate_k=10,
        top_k=3,
        _env_file=None,
    )


@pytest.fixture
def pipeline(settings: Settings) -> RAGPipeline:
    p = RAGPipeline(settings, FakeEmbedder(), FakeGenerator())
    p.ingest()
    return p
