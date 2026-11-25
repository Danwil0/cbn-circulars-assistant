"""Score retrieval and answers against a hand-written question suite.

Each line of the questions file is JSON:

    {"id": "q01",
     "question": "What is the weekly cash withdrawal limit for individuals?",
     "expected_sources": ["cash_withdrawal_policy_2022.pdf"],   # file names or circular refs
     "must_include": ["N500,000"],                               # facts the answer must state
     "answerable": true}                                         # false = should abstain

Retrieval is scored for every mode (dense, sparse, hybrid) so you can see what the
hybrid fusion buys you. Answers are only generated with --generate, since that calls
the LLM once per question.
"""

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from statistics import mean

from .models import ScoredChunk
from .pipeline import RAGPipeline

MODES = ("dense", "sparse", "hybrid")


@dataclass
class Question:
    id: str
    question: str
    expected_sources: list[str] = field(default_factory=list)
    must_include: list[str] = field(default_factory=list)
    answerable: bool = True
    note: str = ""


def load_questions(path: Path) -> list[Question]:
    with path.open(encoding="utf-8") as f:
        return [Question(**json.loads(line)) for line in f if line.strip() and not line.startswith("//")]


def _norm(s: str) -> str:
    return s.lower().replace("₦", "n").replace(",", "").replace(" ", "")


def _matches(source: str, reference: str, expected: list[str]) -> bool:
    """True if a file name (with or without extension) or circular reference is in `expected`."""
    keys = {_norm(Path(source).name), _norm(Path(source).stem), _norm(reference)} - {""}
    return any(_norm(e) in keys for e in expected)


def is_relevant(hit: ScoredChunk, expected: list[str]) -> bool:
    return _matches(hit.chunk.source, hit.chunk.reference, expected)


def retrieval_metrics(hits: list[ScoredChunk], expected: list[str]) -> dict:
    """hit@k, recall@k (share of expected circulars found) and reciprocal rank."""
    first_rank = next((i for i, h in enumerate(hits, 1) if is_relevant(h, expected)), None)
    found = {e for e in expected for h in hits if is_relevant(h, [e])}
    return {
        "hit": float(first_rank is not None),
        "recall": len(found) / len(expected),
        "rr": 1.0 / first_rank if first_rank else 0.0,
    }


def answer_metrics(result: dict, q: Question) -> dict:
    abstained = result["abstained"]
    out = {"abstention_correct": float(abstained != q.answerable)}
    if not q.answerable or abstained:
        return out

    answer = _norm(result["answer"])
    if q.must_include:
        out["fact_recall"] = sum(_norm(f) in answer for f in q.must_include) / len(q.must_include)

    v = result["verification"]
    out["citation_coverage"] = v["citation_coverage"]
    out["supported_rate"] = v["supported_rate"]
    out["invalid_citations"] = float(bool(v["invalid_citations"]))
    if q.expected_sources and v["cited_sources"]:
        by_n = {s["n"]: s for s in result["sources"]}
        relevant = [
            n
            for n in v["cited_sources"]
            if _matches(by_n[n]["source"], by_n[n]["reference"], q.expected_sources)
        ]
        out["citation_precision"] = len(relevant) / len(v["cited_sources"])
    return out


def run(
    pipeline: RAGPipeline,
    questions: list[Question],
    k: int,
    generate: bool = False,
    delay: float = 0.0,
    out_dir: Path = Path("eval/results"),
) -> dict:
    warnings = [
        f"{q.id}: no expected_sources yet, so it is left out of retrieval scores"
        for q in questions
        if q.answerable and not q.expected_sources
    ]
    scored = [q for q in questions if q.answerable and q.expected_sources]

    per_question: dict[str, dict] = {q.id: {"question": q.question} for q in questions}
    retrieval: dict[str, dict] = {}
    for mode in MODES:
        rows = []
        for q in scored:
            hits = pipeline.search(q.question, k, mode)
            m = retrieval_metrics(hits, q.expected_sources)
            rows.append(m)
            per_question[q.id][mode] = {**m, "retrieved": [h.chunk.source for h in hits]}
        retrieval[mode] = {
            f"hit@{k}": _avg(rows, "hit"),
            f"recall@{k}": _avg(rows, "recall"),
            "mrr": _avg(rows, "rr"),
        }

    generation = None
    if generate:
        rows = []
        for i, q in enumerate(questions):
            if i and delay:
                time.sleep(delay)  # stay under free-tier rate limits
            result = pipeline.answer(q.question, k, "hybrid")
            m = answer_metrics(result, q)
            rows.append(m)
            per_question[q.id]["answer"] = {**m, "text": result["answer"], "abstained": result["abstained"]}
        generation = {
            key: _avg(rows, key)
            for key in (
                "fact_recall",
                "citation_precision",
                "citation_coverage",
                "supported_rate",
                "invalid_citations",
                "abstention_correct",
            )
        }

    report = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "settings": {
            "k": k,
            "fusion": pipeline.settings.fusion,
            "rrf_k": pipeline.settings.rrf_k,
            "dense_weight": pipeline.settings.dense_weight,
            "sparse_weight": pipeline.settings.sparse_weight,
            "chunk_size": pipeline.settings.chunk_size,
            "chunk_overlap": pipeline.settings.chunk_overlap,
            "embedder": pipeline.embedder.name,
            "generation_model": pipeline.settings.generation_model,
        },
        "questions": len(questions),
        "scored_for_retrieval": len(scored),
        "retrieval": retrieval,
        "generation": generation,
        "warnings": warnings,
        "per_question": per_question,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"run-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    report["saved_to"] = str(path)
    return report


def format_report(report: dict) -> str:
    k = report["settings"]["k"]
    lines = [
        f"Retrieval ({report['scored_for_retrieval']} questions, k={k}, fusion={report['settings']['fusion']})",
        "",
        f"| mode   | hit@{k} | recall@{k} | MRR   |",
        "|--------|-------|----------|-------|",
    ]
    for mode, m in report["retrieval"].items():
        lines.append(f"| {mode:<6} | {_fmt(m[f'hit@{k}'])} | {_fmt(m[f'recall@{k}'])}    | {_fmt(m['mrr'])} |")
    if report["generation"]:
        lines += ["", "Answers (hybrid)", "", "| metric | value |", "|---|---|"]
        lines += [f"| {key} | {_fmt(v)} |" for key, v in report["generation"].items()]
    if report["warnings"]:
        lines += ["", *[f"warning: {w}" for w in report["warnings"]]]
    lines += ["", f"Full report: {report['saved_to']}"]
    return "\n".join(lines)


def _avg(rows: list[dict], key: str) -> float | None:
    values = [r[key] for r in rows if key in r]
    return round(mean(values), 3) if values else None


def _fmt(v: float | None) -> str:
    return "  -  " if v is None else f"{v:.3f}"
