"""Turn CBN circular PDFs (or .txt/.md files) into clean Documents with metadata."""

import hashlib
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import pymupdf

from .models import Document
from .ocr import PageOCR

SUPPORTED_SUFFIXES = {".pdf", ".txt", ".md"}
MIN_DOC_CHARS = 50  # below this a PDF is almost certainly a scan with no text layer
MIN_PAGE_CHARS = 50  # same test for a single page

_PAGE_NUMBER = re.compile(r"^(page\s*)?\d{1,3}(\s*(of|/)\s*\d{1,3})?$", re.I)
_HYPHEN_BREAK = re.compile(r"(\w)-\s*\n\s*(\w)")
_SPACES = re.compile(r"[ \t ]+")

_REF_LABELLED = re.compile(r"Ref(?:erence)?\.?\s*(?:No\.?)?\s*[:\-]?\s*([A-Z]{2,6}(?:/[A-Z0-9.]{1,10}){2,7})")
_REF_BARE = re.compile(r"\b([A-Z]{2,6}(?:/[A-Z0-9]{1,10}){3,7})\b")

_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_DATE_DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTHS}),?\s+(\d{{4}})\b", re.I)
_DATE_MDY = re.compile(rf"\b({_MONTHS})\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I)

_SUBJECT = re.compile(r"^(?:RE|SUBJECT|SUBJ)\s*[:\-–—]\s*(.+)$", re.I)
_LETTERHEAD = re.compile(r"central bank of nigeria|garki|abuja|p\.?m\.?b|website|e-?mail|tel", re.I)


def load_documents(
    raw_dir: Path, catalogue: dict | None = None, ocr: PageOCR | None = None
) -> tuple[list[Document], list[str]]:
    """Parse every supported file under raw_dir. Returns documents and human-readable warnings.

    `catalogue` maps a file name to its entry from the CBN website's listing. When a
    file is in it, the site's title, reference and date replace the ones guessed
    from the PDF text. `ocr`, when given, reads pages that are scanned images.
    """
    catalogue = catalogue or {}
    docs: list[Document] = []
    warnings: list[str] = []
    paths = sorted(p for p in raw_dir.rglob("*") if p.suffix.lower() in SUPPORTED_SUFFIXES)
    if ocr:
        # OCR is slow, so read the short circulars first; an interrupted run still covers most of them.
        paths.sort(key=lambda p: p.stat().st_size)
    for path in paths:
        try:
            doc = parse_file(path, raw_dir, ocr)
        except Exception as exc:  # one corrupt PDF should not stop the whole ingest
            warnings.append(f"{path.name}: could not be read ({exc})")
            continue
        if len(doc.text) < MIN_DOC_CHARS:
            warnings.append(f"{path.name}: no extractable text, probably a scanned PDF that needs OCR (pip install -e \".[ocr]\")")
            continue
        entry = catalogue.get(path.name)
        if entry:
            doc.title = entry.title or doc.title
            # The site's reference field sometimes holds a note instead ("CCD 21 Dec 2022").
            doc.reference = entry.ref_no if "/" in entry.ref_no else doc.reference
            doc.date = entry.date or doc.date
            doc.url = entry.url
        docs.append(doc)
    docs.sort(key=lambda d: d.source)
    return docs, warnings


def parse_file(path: Path, root: Path | None = None, ocr: PageOCR | None = None) -> Document:
    data = path.read_bytes()
    doc_id = hashlib.sha1(data).hexdigest()[:16]
    if path.suffix.lower() == ".pdf":
        pages = _pdf_pages(data, doc_id, ocr)
    else:
        pages = data.decode("utf-8", errors="replace").split("\f")

    # Metadata comes from the raw first page, where the original line breaks still exist.
    head = "\n".join(pages)[:3000]
    text, page_starts = _join_pages(_clean_pages(pages))
    return Document(
        doc_id=doc_id,
        source=str(path.relative_to(root)) if root else path.name,
        title=extract_title(head, fallback=path.stem),
        text=text,
        page_starts=page_starts,
        reference=extract_reference(head),
        date=extract_date(head),
    )


def _pdf_pages(data: bytes, doc_id: str, ocr: PageOCR | None = None) -> list[str]:
    """Text of each page, built from PyMuPDF's layout blocks so paragraphs stay intact.

    A page with almost no text layer is a scanned image; it is read with OCR when available.
    """
    pages = []
    cache = ocr.document_pages(doc_id) if ocr else {}
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        for page in pdf:
            blocks = page.get_text("blocks", sort=True)
            paragraphs = [b[4] for b in blocks if b[6] == 0]  # block_type 0 is text, 1 is image
            text = "\n\n".join(paragraphs)
            if ocr and len(text.strip()) < MIN_PAGE_CHARS:
                text = ocr.page_text(page, doc_id, cache)
            pages.append(text)
    return pages


def _clean_pages(pages: list[str]) -> list[str]:
    """Fix hyphenated line breaks, unwrap lines, and drop running headers, footers and page numbers."""
    split_pages = []
    for page in pages:
        page = _HYPHEN_BREAK.sub(r"\1\2", page)
        paragraphs = []
        for para in re.split(r"\n\s*\n", page):
            para = _SPACES.sub(" ", " ".join(line.strip() for line in para.splitlines())).strip()
            if para and not _PAGE_NUMBER.match(para):
                paragraphs.append(para)
        split_pages.append(paragraphs)

    # A paragraph that repeats on most pages (digits ignored) is a running header or footer.
    repeated: set[str] = set()
    if len(split_pages) >= 3:
        counts = Counter(shape for paras in split_pages for shape in {_shape(p) for p in paras})
        repeated = {shape for shape, n in counts.items() if n >= 0.6 * len(split_pages)}

    return ["\n\n".join(p for p in paras if _shape(p) not in repeated) for paras in split_pages]


def _shape(paragraph: str) -> str:
    return re.sub(r"\d+", "#", paragraph.lower())


def _join_pages(pages: list[str]) -> tuple[str, list[int]]:
    starts, parts, offset = [], [], 0
    for page in pages:
        starts.append(offset)
        parts.append(page)
        offset += len(page) + 2  # the "\n\n" separator
    return "\n\n".join(parts), starts


def extract_reference(text: str) -> str:
    match = _REF_LABELLED.search(text) or _REF_BARE.search(text)
    return match.group(1).rstrip("./") if match else ""


def extract_date(text: str) -> str:
    """First date printed near the top of the circular, as ISO YYYY-MM-DD."""
    candidates = []
    for m in _DATE_DMY.finditer(text):
        candidates.append((m.start(), m.group(1), m.group(2), m.group(3)))
    for m in _DATE_MDY.finditer(text):
        candidates.append((m.start(), m.group(2), m.group(1), m.group(3)))
    for _, day, month, year in sorted(candidates):
        try:
            return datetime.strptime(f"{day} {month} {year}", "%d %B %Y").date().isoformat()
        except ValueError:
            continue
    return ""


def extract_title(text: str, fallback: str) -> str:
    """The circular's "RE:" subject line, else its first capitalised heading, else the file name.

    Expects text with its original line breaks. Subjects are usually in capitals and
    often wrap, so following all-caps lines are joined on.
    """
    lines = [line.strip() for line in text.splitlines()]
    for i, line in enumerate(lines):
        subject = _SUBJECT.match(line)
        if subject:
            return _with_continuation(subject.group(1), lines[i + 1 :])
    for i, line in enumerate(lines[:40]):
        if 3 <= len(line.split()) <= 30 and line.isupper() and not _LETTERHEAD.search(line):
            return _with_continuation(line, lines[i + 1 :])
    return re.sub(r"[_\-]+", " ", fallback).strip()


def _with_continuation(first: str, rest: list[str]) -> str:
    parts = [first.strip()]
    for line in rest:
        if not line or not line.isupper() or _LETTERHEAD.search(line) or sum(map(len, parts)) > 200:
            break
        parts.append(line)
    return " ".join(parts).rstrip(".:")[:250]
