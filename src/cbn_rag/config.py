"""Runtime settings, read from environment variables or a .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="CBN_RAG_", extra="ignore", populate_by_name=True
    )

    # Gemini. GEMINI_API_KEY is read without the prefix so it matches Google's own docs.
    gemini_api_key: str = Field(default="", validation_alias="GEMINI_API_KEY")
    generation_model: str = "gemini-3.8-flash"
    fallback_model: str = "gemini-3.5-flash-lite"  # used when the main model errors or times out
    request_timeout: int = 30  # seconds
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 768
    temperature: float = 0.1

    # Paths
    raw_dir: Path = Path("data/raw")
    index_dir: Path = Path("data/index")
    catalogue_path: Path = Path("data/catalogue.json")  # written by `cbn-rag fetch`
    ocr_dir: Path = Path("data/ocr")  # cached text of scanned pages
    ocr: bool = True  # read scanned pages when the OCR extra is installed
    collection: str = "cbn_circulars"

    # Chunking (characters, not tokens; ~4 chars per token for English)
    chunk_size: int = 1200
    chunk_overlap: int = 200

    # Retrieval
    candidate_k: int = 20  # results pulled from each retriever before fusion
    top_k: int = 6  # chunks passed to the LLM
    fusion: Literal["rrf", "weighted"] = "rrf"
    rrf_k: int = 60
    dense_weight: float = 1.0
    sparse_weight: float = 1.0

    @property
    def chroma_dir(self) -> Path:
        return self.index_dir / "chroma"

    @property
    def chunks_path(self) -> Path:
        return self.index_dir / "chunks.jsonl"


@lru_cache
def get_settings() -> Settings:
    return Settings()
