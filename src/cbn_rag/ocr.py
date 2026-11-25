"""OCR for scanned circulars, which have no text layer for PyMuPDF to read.

Many CBN circulars are signed letters scanned to PDF. RapidOCR runs offline on the
CPU, so no API key or system install is needed (pip install -e ".[ocr]"). It takes a
few seconds per page, so every page's text is cached in data/ocr and only read once.
"""

import json
import logging
import re
from pathlib import Path

import pymupdf

log = logging.getLogger(__name__)

MIN_CONFIDENCE = 0.5
# OCR reads the naira sign as "#"; put it back so amounts look right in answers.
_NAIRA = re.compile(r"#\s?(?=\d)")


class PageOCR:
    def __init__(self, cache_dir: Path, dpi: int = 150):
        self.cache_dir = cache_dir
        self.dpi = dpi
        self._engine = None

    @staticmethod
    def available() -> bool:
        try:
            import rapidocr_onnxruntime  # noqa: F401
        except ImportError:
            return False
        return True

    def document_pages(self, doc_id: str) -> dict[str, str]:
        path = self.cache_dir / f"{doc_id}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def page_text(self, page: pymupdf.Page, doc_id: str, cache: dict[str, str]) -> str:
        """Text of one scanned page, from the cache if it has been read before."""
        key = str(page.number)
        if key not in cache:
            cache[key] = self._read(page)
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            (self.cache_dir / f"{doc_id}.json").write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        return cache[key]

    def _read(self, page: pymupdf.Page) -> str:
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR

        if self._engine is None:
            self._engine = RapidOCR()
        pix = page.get_pixmap(dpi=self.dpi, colorspace=pymupdf.csGRAY)
        image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
        result, _ = self._engine(image, use_cls=False)  # circulars are scanned upright
        lines = [
            (box[0][1], box[0][0], box[3][1] - box[0][1], text)
            for box, text, confidence in result or []
            if float(confidence) >= MIN_CONFIDENCE and text.strip()
        ]
        return _NAIRA.sub("₦", layout(lines))


def layout(lines: list[tuple[float, float, float, str]]) -> str:
    """Rebuild paragraphs from OCR lines given as (top, left, height, text).

    Pieces at the same height are one line of text. A vertical gap noticeably larger
    than the line height starts a new paragraph.
    """
    if not lines:
        return ""
    lines = sorted(lines)
    rows: list[list[tuple[float, float, float, str]]] = [[lines[0]]]
    for line in lines[1:]:
        top, _, height, _ = rows[-1][0]
        if line[0] - top < 0.6 * max(height, 1):
            rows[-1].append(line)
        else:
            rows.append([line])

    paragraphs: list[list[str]] = []
    previous_bottom = None
    for row in rows:
        top, height = row[0][0], max(r[2] for r in row)
        text = " ".join(r[3].strip() for r in sorted(row, key=lambda r: r[1]))
        if previous_bottom is None or top - previous_bottom > 0.9 * height:
            paragraphs.append([text])
        else:
            paragraphs[-1].append(text)
        previous_bottom = top + height
    return "\n\n".join("\n".join(p) for p in paragraphs)
