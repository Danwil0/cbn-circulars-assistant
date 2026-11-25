"""Check that an answer's inline citations exist and actually back up what they're attached to.

This is a cheap lexical check, not an entailment model: a sentence counts as supported
when most of its meaningful words (including every number) appear in the sources it
cites. It reliably catches citations to the wrong source and invented figures.
"""

import re
from dataclasses import dataclass, field
from typing import Literal

from .models import ScoredChunk
from .text import content_tokens

_CITATION = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_LIST_MARKER = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
MIN_CONTENT_WORDS = 3  # shorter fragments ("Key points:") aren't checked

Status = Literal["supported", "weak", "uncited", "invalid"]


@dataclass
class SentenceCheck:
    text: str
    citations: list[int]
    support: float  # share of the sentence's content words found in its cited sources
    status: Status
    missing_numbers: list[str] = field(default_factory=list)


@dataclass
class Verification:
    sentences: list[SentenceCheck]
    cited: list[int]  # valid source numbers used anywhere in the answer
    invalid: list[int]  # source numbers that don't exist

    @property
    def citation_coverage(self) -> float:
        """Share of factual sentences that carry at least one valid citation."""
        if not self.sentences:
            return 1.0
        return sum(s.status in ("supported", "weak") for s in self.sentences) / len(self.sentences)

    @property
    def supported_rate(self) -> float:
        """Share of factual sentences whose citations back them up."""
        if not self.sentences:
            return 1.0
        return sum(s.status == "supported" for s in self.sentences) / len(self.sentences)

    def to_dict(self) -> dict:
        return {
            "cited_sources": self.cited,
            "invalid_citations": self.invalid,
            "citation_coverage": round(self.citation_coverage, 3),
            "supported_rate": round(self.supported_rate, 3),
            "sentences": [s.__dict__ for s in self.sentences],
        }


def split_sentences(answer: str) -> list[str]:
    """Split on line breaks and sentence ends, keeping a trailing "[2]" with its sentence."""
    sentences: list[str] = []
    for line in answer.splitlines():
        line = _LIST_MARKER.sub("", line).replace("**", "").strip()
        if not line:
            continue
        for part in _SENTENCE_END.split(line):
            # "...is N500,000. [1]" splits into "...N500,000." and "[1]"; glue them back.
            if sentences and _CITATION.sub("", part).strip(" .") == "" and part.strip():
                sentences[-1] = f"{sentences[-1]} {part.strip()}"
            elif part.strip():
                sentences.append(part.strip())
    return sentences


def verify(answer: str, sources: list[ScoredChunk], min_support: float = 0.6) -> Verification:
    source_tokens = [
        content_tokens(f"{s.chunk.title} {s.chunk.reference} {s.chunk.date} {s.chunk.text}")
        for s in sources
    ]
    checks: list[SentenceCheck] = []
    cited: set[int] = set()
    invalid: set[int] = set()

    for sentence in split_sentences(answer):
        numbers = [int(n) for group in _CITATION.findall(sentence) for n in re.split(r"[,;]", group)]
        claim = _CITATION.sub("", sentence)
        words = content_tokens(claim)
        if len(words) < MIN_CONTENT_WORDS:
            continue

        valid = sorted({n for n in numbers if 1 <= n <= len(sources)})
        bad = sorted({n for n in numbers if not 1 <= n <= len(sources)})
        cited.update(valid)
        invalid.update(bad)

        if not valid:
            status: Status = "invalid" if bad else "uncited"
            checks.append(SentenceCheck(sentence, numbers, 0.0, status))
            continue

        evidence = set().union(*(source_tokens[n - 1] for n in valid))
        support = len(words & evidence) / len(words)
        # A figure that appears in none of the cited sources is the classic hallucination.
        missing = sorted(
            {n for n in _NUMBER.findall(claim.replace(",", "")) if n not in evidence}
        )
        status = "supported" if support >= min_support and not missing else "weak"
        checks.append(SentenceCheck(sentence, valid, round(support, 3), status, missing))

    return Verification(sentences=checks, cited=sorted(cited), invalid=sorted(invalid))
