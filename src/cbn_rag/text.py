"""Tokenisation shared by BM25 and citation checking."""

import re

STOPWORDS = frozenset(
    """a an and are as at be been but by can could did do does for from had has have
    he her his how i if in into is it its may me might must my no not of on or our
    shall she should so than that the their them then there these they this those
    to too under up us was we were what when where which while who whom why will
    with would you your all any also other such only same own more most some each
    please hereby herein thereof whereas""".split()
)

# "500,000" -> "500000" so amounts survive as a single token.
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}\b)")
# Letters and numbers split apart, so "N500,000" matches a query for "500,000".
_TOKEN = re.compile(r"[a-z]+|\d+(?:\.\d+)?")


_SUFFIXES = ("ations", "ation", "ings", "ing", "ies", "es", "ed", "ly", "al", "s")


def stem(word: str) -> str:
    """Light suffix stripping so "withdrawals", "withdrawal" and "withdraw" all match.

    Applied until nothing changes, so a word and its plural always end up the same.
    """
    if word.isdigit() or len(word) < 5:
        return word
    while True:
        for suffix in _SUFFIXES:
            if word.endswith(suffix) and len(word) - len(suffix) >= 4:
                word = word[: -len(suffix)] + ("y" if suffix == "ies" else "")
                break
        else:
            return word


def tokenize(text: str) -> list[str]:
    """Lowercase, stemmed word and number tokens with stopwords and single letters removed.

    Circular reference numbers such as ``BSD/DIR/GEN/LAB/12/045`` split into their
    parts, so a query for the full reference still matches every segment.
    """
    text = _THOUSANDS.sub("", text.lower())
    return [
        stem(t)
        for t in _TOKEN.findall(text)
        if t not in STOPWORDS and not (len(t) == 1 and t.isalpha())
    ]


def content_tokens(text: str) -> set[str]:
    """Distinct tokens that carry meaning (used to check a sentence against its sources)."""
    return {t for t in tokenize(text) if len(t) > 2 or t.isdigit()}
