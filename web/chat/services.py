"""The bridge between Django and the RAG engine in src/cbn_rag.

Views call ask(); nothing else in the site needs to know how retrieval works.
The pipeline is built once, on first use, because loading the indexes takes a moment.
"""

import logging
import threading

from django.conf import settings
from google.genai import errors

from cbn_rag.config import Settings
from cbn_rag.indexes import IndexMismatch
from cbn_rag.pipeline import MissingAPIKey, RAGPipeline

log = logging.getLogger(__name__)

_pipeline: RAGPipeline | None = None
_lock = threading.Lock()


class RagUnavailable(Exception):
    """The assistant can't answer right now; the message is safe to show the user."""


def get_pipeline() -> RAGPipeline:
    global _pipeline
    with _lock:
        if _pipeline is None:
            rag_settings = Settings(
                _env_file=settings.RAG_ENV_FILE,
                raw_dir=settings.RAG_RAW_DIR,
                index_dir=settings.RAG_INDEX_DIR,
                catalogue_path=settings.RAG_CATALOGUE,
            )
            _pipeline = RAGPipeline.from_settings(rag_settings)
        return _pipeline


def ask(question: str, history: list[tuple[str, str]] | None = None) -> dict:
    try:
        pipeline = get_pipeline()
        if len(pipeline.store) == 0:
            raise RagUnavailable("No circulars are indexed yet. Run `cbn-rag ingest` and try again.")
        return pipeline.answer(question, history=history)
    except MissingAPIKey:
        raise RagUnavailable("The Gemini API key is missing. Add GEMINI_API_KEY to the .env file and restart the site.")
    except IndexMismatch as exc:
        raise RagUnavailable(str(exc))
    except errors.APIError as exc:
        log.warning("Gemini call failed: %s", exc)
        if exc.code == 429:
            if "per day" in str(exc).lower():
                raise RagUnavailable("Today's free Gemini quota is used up. Try again tomorrow.")
            raise RagUnavailable("The Gemini API rate limit was reached. Wait a minute and ask again.")
        raise RagUnavailable("The Gemini API returned an error. Check your API key and try again.")
