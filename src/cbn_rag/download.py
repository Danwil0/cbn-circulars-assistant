"""Fetch circular PDFs listed in a text file (one URL per line) into data/raw."""

import re
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests

USER_AGENT = "Mozilla/5.0 (compatible; cbn-rag/0.1; research use)"


def read_urls(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]


def filename_for(url: str) -> str:
    name = unquote(Path(urlparse(url).path).name) or "circular.pdf"
    name = re.sub(r"[^\w.\-]+", "_", name)
    return name if name.lower().endswith(".pdf") else f"{name}.pdf"


def download(urls: list[str], dest: Path, session: requests.Session | None = None) -> list[str]:
    """Download each URL unless the file is already there. Returns one status line per URL."""
    dest.mkdir(parents=True, exist_ok=True)
    session = session or requests.Session()
    session.headers.setdefault("User-Agent", USER_AGENT)
    log = []
    for url in urls:
        target = dest / filename_for(url)
        if target.exists():
            log.append(f"skip  {target.name} (already downloaded)")
            continue
        try:
            resp = session.get(url, timeout=60)
            resp.raise_for_status()
        except requests.RequestException as exc:
            log.append(f"FAIL  {url}: {exc}")
            continue
        if not resp.content.startswith(b"%PDF"):
            log.append(f"FAIL  {url}: response is not a PDF")
            continue
        target.write_bytes(resp.content)
        log.append(f"ok    {target.name} ({len(resp.content) // 1024} KB)")
    return log
