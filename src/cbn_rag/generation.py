"""Grounded answer generation with Gemini."""

import logging
from typing import Protocol

import httpx
from google import genai
from google.genai import errors, types

from .models import ScoredChunk

log = logging.getLogger(__name__)

ABSTAIN_TOKEN = "<NOT_FOUND>"
ABSTAIN_MESSAGE = "I couldn't find the answer to that in the circulars and tax laws that have been indexed."

SYSTEM_PROMPT = f"""You answer questions about Central Bank of Nigeria (CBN) circulars and Nigeria's 2025 tax laws.
You are given numbered source excerpts. Follow these rules exactly:

1. Use only facts stated in the sources. Do not add outside knowledge, even if you know the answer.
2. End every sentence that states a fact with the number of the source(s) that support it,
   in square brackets: [2] or [1][3]. Never cite a number that is not in the source list.
3. Copy figures, limits, percentages, dates, section numbers and reference numbers exactly as written.
4. If sources conflict, say so, cite both, and note which document is more recent.
5. If the sources do not contain the answer, reply with exactly {ABSTAIN_TOKEN} and nothing else.
6. Answer directly in a few sentences or a short list. No preamble, no closing summary."""


CONDENSE_PROMPT = """Rewrite the follow-up as one standalone question about Central Bank of Nigeria
circulars or Nigerian tax law, filling in anything it refers to from the conversation. If it already stands alone,
return it unchanged. Reply with the question only."""


class Generator(Protocol):
    def generate(self, question: str, sources: list[ScoredChunk]) -> str: ...


def format_sources(sources: list[ScoredChunk]) -> str:
    blocks = []
    for n, sc in enumerate(sources, start=1):
        c = sc.chunk
        details = [c.title]
        if c.reference:
            details.append(f"Ref {c.reference}")
        if c.date:
            details.append(f"dated {c.date}")
        pages = f"p. {c.page_start}" if c.page_start == c.page_end else f"pp. {c.page_start}-{c.page_end}"
        details.append(pages)
        blocks.append(f"[{n}] {' | '.join(details)}\n{c.text}")
    return "\n\n---\n\n".join(blocks)


def build_prompt(question: str, sources: list[ScoredChunk]) -> str:
    return f"SOURCES:\n\n{format_sources(sources)}\n\nQUESTION: {question}"


class GeminiGenerator:
    def __init__(self, client: genai.Client, model: str, temperature: float = 0.1, fallback_model: str = ""):
        self.client = client
        self.model = model
        self.temperature = temperature
        self.fallback_model = fallback_model

    def _call(self, contents: str, system: str, temperature: float) -> str:
        """Ask the main model; if it is overloaded or times out, ask the fallback model once."""
        config = types.GenerateContentConfig(system_instruction=system, temperature=temperature)
        try:
            response = self.client.models.generate_content(model=self.model, contents=contents, config=config)
        except (errors.ServerError, httpx.TimeoutException) as exc:
            if not self.fallback_model or self.fallback_model == self.model:
                raise
            log.warning("%s failed (%s); using %s", self.model, type(exc).__name__, self.fallback_model)
            response = self.client.models.generate_content(model=self.fallback_model, contents=contents, config=config)
        return (response.text or "").strip()

    def generate(self, question: str, sources: list[ScoredChunk]) -> str:
        return self._call(build_prompt(question, sources), SYSTEM_PROMPT, self.temperature)

    def condense(self, question: str, history: list[tuple[str, str]]) -> str:
        """Rewrite a follow-up question so it makes sense without the chat before it."""
        turns = "\n".join(f"User: {q}\nAssistant: {a[:600]}" for q, a in history[-3:])
        return self._call(f"CONVERSATION:\n{turns}\n\nFOLLOW-UP: {question}", CONDENSE_PROMPT, 0)
