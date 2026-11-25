import json
from pathlib import Path

import requests
from conftest import FakeGenerator
from fastapi.testclient import TestClient

from cbn_rag.api import create_app
from cbn_rag.download import download, filename_for
from cbn_rag.evaluation import Question, run
from cbn_rag.generation import ABSTAIN_MESSAGE, ABSTAIN_TOKEN, build_prompt


def test_api_endpoints(pipeline):
    with TestClient(create_app(pipeline)) as client:
        health = client.get("/health").json()
        assert health["chunks_indexed"] == len(pipeline.store) > 0

        search = client.post("/search", json={"query": "N500 billion capital", "mode": "sparse"}).json()
        assert search["results"][0]["source"] == "recapitalisation_2024.txt"

        ask = client.post("/ask", json={"question": "What is the weekly cash withdrawal limit?"}).json()
        assert "[1]" in ask["answer"] and not ask["abstained"]
        assert ask["verification"]["cited_sources"] == [1]

        assert client.post("/ask", json={"question": ""}).status_code == 422
        assert client.post("/ingest").json()["embedded"] == 0


def test_abstention_replaces_model_output(pipeline):
    pipeline.generator = FakeGenerator(reply=ABSTAIN_TOKEN)
    result = pipeline.answer("What is the SEC crowdfunding capital requirement?")
    assert result["abstained"] and result["answer"] == ABSTAIN_MESSAGE


def test_prompt_numbers_sources_with_their_metadata(pipeline):
    sources = pipeline.search("foreign exchange reporting", top_k=2)
    prompt = build_prompt("q?", sources)
    assert prompt.count("[1]") == 1 and "[2]" in prompt
    assert "Ref " in prompt and "p." in prompt


def test_eval_scores_modes_and_answers(pipeline, tmp_path):
    questions = [
        Question("q1", "weekly cash withdrawal limit for individuals", ["cash_withdrawal_2022"], ["N100,000"]),
        Question("q2", "minimum capital for international banks", ["FPR/DIR/PUB/CIR/001/085"]),
        Question("q3", "unlabelled question"),
        Question("u1", "SEC crowdfunding rules", answerable=False),
    ]
    report = run(pipeline, questions, k=3, generate=True, out_dir=tmp_path)

    assert report["scored_for_retrieval"] == 2
    assert report["retrieval"]["hybrid"]["hit@3"] == 1.0
    assert report["retrieval"]["sparse"]["mrr"] == 1.0
    assert any("q3" in w for w in report["warnings"])
    assert report["generation"]["abstention_correct"] is not None
    assert json.loads(Path(report["saved_to"]).read_text(encoding="utf-8"))["questions"] == 4


class _FakeResponse:
    def __init__(self, content: bytes, status: int = 200):
        self.content, self.status_code = content, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


class _FakeSession:
    headers: dict = {}

    def get(self, url, timeout):
        return _FakeResponse(b"<html>blocked</html>" if "bad" in url else b"%PDF-1.7 ...")


def test_download_saves_pdfs_and_rejects_html(tmp_path):
    log = download(
        ["https://example.org/Out/2024/Circular%20One.pdf", "https://example.org/bad.pdf"],
        tmp_path,
        session=_FakeSession(),
    )
    assert (tmp_path / "Circular_One.pdf").exists()
    assert log[1].startswith("FAIL")
    assert filename_for("https://x.org/a/b?id=3") == "b.pdf"
