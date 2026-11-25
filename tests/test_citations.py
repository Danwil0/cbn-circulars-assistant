from cbn_rag.citations import split_sentences, verify
from cbn_rag.models import Chunk, ScoredChunk


def _source(text: str, title: str = "Review of cash-based transactions") -> ScoredChunk:
    chunk = Chunk("id", "doc", "cash.pdf", title, text, 1, 1, 0, "BSD/DIR/PUB/LAB/015/003", "2022-12-06")
    return ScoredChunk(chunk, 1.0)


SOURCES = [
    _source("The maximum weekly cash withdrawal by individuals shall be N100,000."),
    _source("Withdrawals above the limit attract a processing fee of 5%."),
]


def test_supported_answer_passes():
    v = verify("Individuals may withdraw a maximum of N100,000 in cash per week [1].", SOURCES)
    assert [s.status for s in v.sentences] == ["supported"]
    assert v.cited == [1] and v.invalid == []
    assert v.supported_rate == 1.0


def test_invented_figure_is_flagged_even_with_a_citation():
    v = verify("Individuals may withdraw a maximum of N150,000 in cash per week [1].", SOURCES)
    assert v.sentences[0].status == "weak"
    assert v.sentences[0].missing_numbers == ["150000"]


def test_wrong_source_is_weak_and_nonexistent_source_is_invalid():
    v = verify(
        "Individuals may withdraw a maximum of N100,000 in cash per week [2].\n"
        "Corporate organisations are capped at N500,000 weekly [7].",
        SOURCES,
    )
    assert [s.status for s in v.sentences] == ["weak", "invalid"]
    assert v.invalid == [7]


def test_uncited_claims_lower_coverage():
    v = verify("The processing fee is 5% [2]. Banks must also notify customers by text message.", SOURCES)
    assert [s.status for s in v.sentences] == ["supported", "uncited"]
    assert v.citation_coverage == 0.5


def test_citation_after_full_stop_stays_with_its_sentence():
    assert split_sentences("The fee is 5%. [2]\n- Next point [1]") == ["The fee is 5%. [2]", "Next point [1]"]


def test_grouped_citations_are_parsed():
    v = verify("The fee on withdrawals above the N100,000 limit is 5% [1, 2].", SOURCES)
    assert v.sentences[0].citations == [1, 2]
    assert v.sentences[0].status == "supported"
