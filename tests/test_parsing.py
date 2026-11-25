from pathlib import Path

import pymupdf

from cbn_rag.chunking import chunk_documents
from cbn_rag.parsing import extract_date, extract_reference, extract_title, load_documents, parse_file
from cbn_rag.text import stem, tokenize


def _make_pdf(path: Path, pages: list[str]) -> None:
    pdf = pymupdf.open()
    for body in pages:
        page = pdf.new_page()
        page.insert_text((72, 40), "CBN Circular - Confidential")  # running header
        page.insert_textbox(pymupdf.Rect(72, 80, 520, 700), body, fontsize=11)
        page.insert_text((290, 800), str(pdf.page_count))  # page number footer
    pdf.save(path)


def test_pdf_parsing_drops_headers_and_page_numbers_and_tracks_pages(tmp_path):
    path = tmp_path / "circular.pdf"
    _make_pdf(
        path,
        [
            "Ref: BSD/DIR/GEN/LAB/12/045\n\n14th March, 2024\n\nRE: GUIDELINES ON AGENT BANKING",
            "Agent banking operators shall display their licence at every outlet.",
            "Super-agents must maintain a minimum capital of N50 million.",
        ],
    )
    doc = parse_file(path)

    assert "Confidential" not in doc.text
    assert doc.reference == "BSD/DIR/GEN/LAB/12/045"
    assert doc.date == "2024-03-14"
    assert doc.title == "GUIDELINES ON AGENT BANKING"
    assert len(doc.page_starts) == 3

    chunks = chunk_documents([doc], chunk_size=80, chunk_overlap=0)
    capital = next(c for c in chunks if "N50 million" in c.text)
    assert capital.page_start == capital.page_end == 3


def test_scanned_pdf_is_reported_not_indexed(tmp_path):
    pdf = pymupdf.open()
    pdf.new_page()  # a page with no text layer, like a scan
    pdf.save(tmp_path / "scan.pdf")

    docs, warnings = load_documents(tmp_path)
    assert docs == []
    assert "OCR" in warnings[0]


def test_text_files_split_pages_on_form_feed(raw_dir):
    doc = parse_file(raw_dir / "fx_reporting.txt", raw_dir)
    assert len(doc.page_starts) == 3
    assert doc.source == "fx_reporting.txt"
    assert doc.reference == "TED/FEM/FPC/GEN/01/012"


def test_metadata_extraction():
    assert extract_reference("Our Ref. No: FPR/DIR/PUB/CIR/001/085 dated") == "FPR/DIR/PUB/CIR/001/085"
    assert extract_reference("no reference here") == ""
    assert extract_date("Issued on March 28, 2024 in Abuja") == "2024-03-28"
    assert extract_date("1st April 2023") == "2023-04-01"
    assert extract_date("31st February 2023") == ""
    assert extract_title("CENTRAL BANK OF NIGERIA\n\nSome body text.", "my_file-name") == "my file name"


def test_tokenize_keeps_amounts_and_reference_parts():
    tokens = tokenize("Withdrawals above N500,000 per week; Ref BSD/DIR/GEN/LAB/12/045 at 2.5%")
    assert "500000" in tokens
    assert {"bsd", "dir", "gen", "lab", "12", "045", "2.5"} <= set(tokens)
    assert tokenize("the of and") == []
    assert stem("withdrawals") == stem("withdrawal") == stem("withdraw")
    assert stem("policies") == stem("policy")
