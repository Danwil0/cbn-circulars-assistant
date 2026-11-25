"""The CBN website's own list of circulars: fetch it, pick a corpus, download the PDFs.

cbn.gov.ng serves its circulars table from a public JSON endpoint. Each entry has the
reference number, title, date and PDF link, which is far more reliable than guessing
those from the PDF text. The chosen entries are saved to data/catalogue.json, and
ingest uses that file as the source of truth for each circular's metadata.
"""

import json
import re
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

import requests

BASE_URL = "https://www.cbn.gov.ng"
LISTING_URL = f"{BASE_URL}/api/GetAllCirculars?format=json"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) cbn-rag/0.2 (research project)"


@dataclass
class Entry:
    cbn_id: int
    ref_no: str
    title: str
    date: str  # ISO YYYY-MM-DD, or "" if the site's date could not be read
    url: str
    filename: str  # name of the PDF inside data/raw
    keywords: str = ""
    audience: str = ""  # e.g. "Circular to all deposit money banks"
    filesize: int = 0
    clicks: int = 0

    @property
    def year(self) -> int:
        return int(self.date[:4]) if self.date else 0


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    return s


def _int(value) -> int:
    try:
        return int(str(value).strip() or 0)
    except ValueError:
        return 0


def _iso_date(raw: str) -> str:
    try:
        return datetime.strptime(raw.strip(), "%d/%m/%Y").date().isoformat()
    except (ValueError, AttributeError):
        return ""


def _filename(cbn_id: int, iso: str, title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:70].rstrip("-")
    return f"{iso[:4] or 'undated'}-{cbn_id}-{slug}.pdf"


def parse_listing(rows: list[dict]) -> list[Entry]:
    entries = []
    for row in rows:
        link = (row.get("link") or "").strip()
        if not link.lower().endswith(".pdf"):
            continue
        title = " ".join((row.get("title") or "").split())
        iso = _iso_date(row.get("documentDate") or "")
        url = link if link.startswith("http") else BASE_URL + quote(link)
        entries.append(
            Entry(
                cbn_id=int(row["id"]),
                ref_no=" ".join((row.get("refNo") or "").split()),
                title=title,
                date=iso,
                url=url,
                filename=_filename(int(row["id"]), iso, title),
                keywords=(row.get("keywords") or "").strip(),
                audience=" ".join((row.get("description") or "").split()),
                filesize=_int(row.get("filesize")),
                clicks=_int(row.get("clickCount")),
            )
        )
    return entries


def fetch_listing(session: requests.Session | None = None) -> list[Entry]:
    resp = (session or _session()).get(LISTING_URL, timeout=60)
    resp.raise_for_status()
    return parse_listing(resp.json())


def select(
    entries: list[Entry],
    since_year: int = 2023,
    landmark_from_year: int = 2019,
    landmarks: int = 40,
    max_mb: float = 8.0,
) -> list[Entry]:
    """Pick a corpus: every recent circular, plus the most-read ones from the years before.

    Recent circulars are what people ask about; the most-clicked older ones are the
    rules still in force that newer circulars keep referring back to. Very large PDFs
    (usually scanned books or full frameworks) are left out to keep indexing cheap.
    """
    limit = max_mb * 1024 * 1024
    usable = [e for e in entries if e.date and 0 < e.filesize <= limit and e.year <= date.today().year]
    recent = [e for e in usable if e.year >= since_year]
    older = [e for e in usable if landmark_from_year <= e.year < since_year]
    older.sort(key=lambda e: e.clicks, reverse=True)
    chosen = recent + older[:landmarks]
    chosen.sort(key=lambda e: e.date, reverse=True)
    return chosen


def download(
    entries: list[Entry], raw_dir: Path, delay: float = 0.5, session: requests.Session | None = None
) -> tuple[list[Entry], list[str]]:
    """Download each entry's PDF unless it is already there. Returns (saved entries, log lines)."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    session = session or _session()
    saved, log = [], []
    for entry in entries:
        target = raw_dir / entry.filename
        if target.exists():
            saved.append(entry)
            continue
        try:
            resp = session.get(entry.url, timeout=120)
            resp.raise_for_status()
        except requests.RequestException as exc:
            log.append(f"FAIL  {entry.title[:60]}: {exc}")
            continue
        if not resp.content.lstrip()[:5].startswith(b"%PDF"):
            log.append(f"FAIL  {entry.title[:60]}: response is not a PDF")
            continue
        target.write_bytes(resp.content)
        saved.append(entry)
        log.append(f"ok    {entry.filename} ({len(resp.content) // 1024} KB)")
        time.sleep(delay)  # be polite to the CBN server
    return saved, log


def save_catalogue(entries: list[Entry], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([asdict(e) for e in entries], indent=2, ensure_ascii=False), encoding="utf-8")


EXTRA_DOCUMENTS = "extra_documents.json"


def load_catalogue(path: Path) -> list[Entry]:
    """The downloaded CBN circulars, plus any documents listed by hand in extra_documents.json.

    The extra file sits beside the catalogue and uses the same fields. It is for
    documents that don't come from the CBN website, such as the 2025 tax laws.
    """
    entries: list[Entry] = []
    for file in (path, path.with_name(EXTRA_DOCUMENTS)):
        if file.exists():
            entries += [Entry(**row) for row in json.loads(file.read_text(encoding="utf-8"))]
    return entries
