"""Command line: cbn-rag {ingest,search,ask,eval,serve,download}."""

import argparse
import json
import logging
import sys
import textwrap
from dataclasses import asdict
from pathlib import Path

from .config import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cbn-rag", description="RAG over CBN circulars")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ingest = sub.add_parser("ingest", help="parse data/raw and update both indexes")
    p_ingest.add_argument("--limit", type=int, help="embed at most this many new chunks in this run")
    p_ingest.add_argument("--only", default="", help="only embed files whose name contains this text, e.g. tax")

    p = sub.add_parser("search", help="show retrieved chunks without calling the LLM")
    p.add_argument("query")
    p.add_argument("--mode", choices=["hybrid", "dense", "sparse"], default="hybrid")
    p.add_argument("-k", type=int, default=None)

    p = sub.add_parser("ask", help="answer a question with citations")
    p.add_argument("question")
    p.add_argument("--mode", choices=["hybrid", "dense", "sparse"], default="hybrid")
    p.add_argument("-k", type=int, default=None)
    p.add_argument("--json", action="store_true", help="print the full JSON result")

    p = sub.add_parser("eval", help="score retrieval (and optionally answers) on a question suite")
    p.add_argument("--questions", type=Path, default=Path("eval/questions.jsonl"))
    p.add_argument("-k", type=int, default=None)
    p.add_argument("--generate", action="store_true", help="also generate and score answers")
    p.add_argument("--delay", type=float, default=0.0, help="seconds between LLM calls")

    sub.add_parser("ocr", help="read scanned PDFs ahead of time (no API key needed; slow the first time)")

    p = sub.add_parser("serve", help="run the HTTP API")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)

    p = sub.add_parser("download", help="download PDFs listed in a file (one URL per line)")
    p.add_argument("urls_file", type=Path)

    p = sub.add_parser("fetch", help="download circulars straight from the CBN website's listing")
    p.add_argument("--since", type=int, default=2023, help="take every circular from this year on")
    p.add_argument("--landmarks", type=int, default=40, help="plus this many most-read older ones")
    p.add_argument("--max-mb", type=float, default=8.0, help="skip PDFs larger than this")

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    settings = get_settings()

    if args.command == "download":
        from .download import download, read_urls

        for line in download(read_urls(args.urls_file), settings.raw_dir):
            print(line)
        return 0

    if args.command == "fetch":
        from . import catalogue

        chosen = catalogue.select(
            catalogue.fetch_listing(), since_year=args.since, landmarks=args.landmarks, max_mb=args.max_mb
        )
        print(f"{len(chosen)} circulars selected, downloading new ones...")
        saved, lines = catalogue.download(chosen, settings.raw_dir)
        catalogue.save_catalogue(saved, settings.catalogue_path)
        for line in lines:
            print(line)
        print(f"{len(saved)} of {len(chosen)} circulars are in {settings.raw_dir}")
        return 0

    if args.command == "ocr":
        from .ocr import PageOCR
        from .pipeline import parse_corpus

        if not PageOCR.available():
            print('error: OCR is not installed. Run: pip install -e ".[ocr]"', file=sys.stderr)
            return 1
        docs, warnings = parse_corpus(settings)
        print(f"{len(docs)} documents readable, {len(warnings)} not")
        for warning in warnings:
            print(f"warning: {warning}")
        return 0

    if args.command == "serve":
        import uvicorn

        uvicorn.run("cbn_rag.api:app", host=args.host, port=args.port)
        return 0

    from .pipeline import MissingAPIKey, RAGPipeline

    try:
        pipeline = RAGPipeline.from_settings(settings)
    except MissingAPIKey as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "ingest":
        report = pipeline.ingest(args.limit, args.only)
        print(
            f"{report.documents} documents -> {report.chunks} chunks "
            f"({report.embedded} embedded, {report.pending} still to do, {report.removed} removed)"
        )
        for warning in report.warnings:
            print(f"warning: {warning}")
        return 0

    if len(pipeline.store) == 0:
        print("error: the index is empty. Put PDFs in data/raw and run `cbn-rag ingest`.", file=sys.stderr)
        return 1

    if args.command == "search":
        for n, hit in enumerate(pipeline.search(args.query, args.k, args.mode), start=1):
            c = hit.chunk
            ranks = ", ".join(f"{name} #{r}" for name, r in hit.ranks.items())
            print(f"[{n}] {c.title} | {c.source} p.{c.page_start} | score {hit.score:.4f} ({ranks})")
            print(textwrap.indent(textwrap.shorten(c.text, 300), "    "), end="\n\n")
        return 0

    if args.command == "ask":
        result = pipeline.answer(args.question, args.k, args.mode)
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0
        print(result["answer"], end="\n\n")
        cited = set(result["verification"]["cited_sources"]) if result["verification"] else set()
        for s in result["sources"]:
            if s["n"] in cited:
                ref = f" ({s['reference']})" if s["reference"] else ""
                print(f"[{s['n']}] {s['title']}{ref} - {s['source']}, p.{s['pages'][0]}")
        v = result["verification"]
        if v and (v["invalid_citations"] or v["supported_rate"] < 1):
            print(
                f"\ncitation check: {v['supported_rate']:.0%} of sentences supported by their sources"
                + (f", invalid citations {v['invalid_citations']}" if v["invalid_citations"] else "")
            )
        return 0

    if args.command == "eval":
        from .evaluation import format_report, load_questions, run

        report = run(
            pipeline,
            load_questions(args.questions),
            k=args.k or settings.top_k,
            generate=args.generate,
            delay=args.delay,
        )
        print(format_report(report))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
